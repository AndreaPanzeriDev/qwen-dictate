from __future__ import annotations

import logging
import os
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import Body, FastAPI

from . import delivery, gnome, warp
from .audio import Recorder, list_input_devices
from .config import Settings, load_settings, pretty_hotkey
from .engine import Transcriber
from .inject import Clipboard, inject_text, warmup_keyboard
from .notify import notify, play_cue
from .presence import PresenceRegistry

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("qwen-dictate")


class DictationService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.recorder = Recorder()
        self.transcriber = Transcriber(settings)
        self.state = "idle"  # idle | recording | transcribing
        self.state_since = time.time()
        self.state_lock = threading.RLock()
        self.last_text = ""
        self.last_error: str | None = None
        self.target: dict | None = None  # app/session where the current dictation started
        self.result_id = 0  # incremented for every transcription that produced text
        self.result_target: dict | None = None
        self.presence = PresenceRegistry()

    def preload_model(self) -> None:
        try:
            self.transcriber.load()
            logger.info("Model %s loaded on %s (%s)", self.settings.model_id, self.transcriber.device, self.transcriber.dtype)
        except Exception:
            logger.exception("Failed to load model")

    def unload_if_unused(self) -> None:
        """Free the model memory after unload_after_minutes without dictations."""
        minutes = load_settings().unload_after_minutes
        with self.state_lock:
            last_used = max(self.state_since, self.transcriber.last_used)
            if minutes <= 0 or self.state != "idle" or time.time() - last_used < minutes * 60:
                return
            if self.transcriber.unload():
                logger.info("Model unloaded after %g minutes without dictations", minutes)

    def watch_unused_model(self) -> None:
        while True:
            time.sleep(30)
            try:
                self.unload_if_unused()
            except Exception:
                logger.exception("Could not unload the model")

    def _restart_if_microphone_stuck(self) -> None:
        """Only a new process frees a stuck microphone: launchd / systemd start it again."""
        if self.recorder.stuck:
            logger.error("The microphone did not close, restarting the daemon")
            # Leave time to deliver the text: Hammerspoon reads /status every second.
            timer = threading.Timer(3.0, os._exit, args=(1,))
            timer.daemon = True
            timer.start()

    def _inject_default(self) -> bool:
        # On macOS Hammerspoon handles paste + UI feedback; on Linux the daemon does it.
        return sys.platform != "darwin"

    def status(self) -> dict:
        with self.state_lock:
            return {
                "status": "ok",
                "state": self.state,
                "state_since": self.state_since,
                "model_loaded": self.transcriber.is_loaded,
                "model_unloaded": self.transcriber.unloaded,
                "model_id": self.settings.model_id,
                "device": self.transcriber.device,
                "load_error": self.transcriber.load_error,
                "last_error": self.last_error,
                "last_text": self.last_text,
                "result_id": self.result_id,
                "result_target": self.result_target,
                "target": self.target if self.state != "idle" else None,
                "language_setting": self.settings.language,
                "hotkey_label": pretty_hotkey(self.settings.hotkey),
                "ui": load_settings().ui_dict(),
            }

    def update_presence(self, payload: dict) -> dict:
        session = warp.normalize_session(payload.get("warp_session"))
        if not session:
            return {"ok": False, "error": "Invalid warp_session"}
        pid = payload.get("pid")
        try:
            pid = int(pid) if pid is not None else None
        except (TypeError, ValueError):
            pid = None
        focused = bool(payload.get("focused"))
        was_focused = self.presence.is_focused(session)
        self.presence.update(
            session,
            focused,
            pid=pid,
            unregister=bool(payload.get("unregister")),
        )
        if focused and not was_focused:
            logger.info("Warp tab focused: %s", session[:8])
        return {"ok": True}

    def _auto_target(self) -> dict | None:
        """Remember where the dictation started on Linux (GNOME Wayland)."""
        if sys.platform != "linux":
            return None
        try:
            available, info = gnome.query_focused_window()
            focused_session = self.presence.focused()
            if available:
                if info is None:
                    return {"warp_session": focused_session} if focused_session else None
                if warp.is_warp_window(info):
                    session = warp.active_session_uuid() or focused_session
                    if session:
                        return {"warp_session": warp.normalize_session(session) or session}
                return {
                    "window_id": info["id"],
                    "app": info.get("app_id") or info.get("wm_class") or "",
                    "pid": info.get("pid"),
                }
            if focused_session:
                return {"warp_session": focused_session}
            return None
        except Exception:
            logger.exception("Could not detect the focused window")
            return None

    def toggle(self, inject: bool | None = None, feedback: bool | None = None, target: dict | None = None) -> dict:
        inject = self._inject_default() if inject is None else inject
        feedback = True if feedback is None else feedback

        with self.state_lock:
            if self.state == "transcribing":
                return {"state": "busy", "message": "Transcription already in progress"}
            if self.state == "idle":
                if self.recorder.stuck:
                    return {"state": "loading", "message": "Restarting, try again in a few seconds"}
                # An unloaded model is reloaded when the recording ends: doing it now stalls
                # Python for up to 150 ms at a time, and the microphone would lose audio.
                if not self.transcriber.is_loaded and not self.transcriber.unloaded:
                    if self.transcriber.load_error:
                        return {"state": "error", "message": f"Model load failed: {self.transcriber.load_error}"}
                    return {"state": "loading", "message": "Model is still loading, try again in a few seconds"}
                s = load_settings()
                try:
                    self.recorder.start(
                        device=s.input_device_arg,
                        max_seconds=s.max_seconds,
                        on_max_reached=self._auto_stop,
                    )
                except Exception as exc:
                    self.last_error = str(exc)
                    logger.exception("Could not open microphone")
                    if feedback:
                        notify("Qwen Dictate — Microphone error", str(exc))
                    play_cue("error", s)
                    return {"state": "error", "message": f"Cannot open microphone: {exc}"}
                if target is None:
                    target = self._auto_target()
                self.state = "recording"
                self.state_since = time.time()
                self.last_error = None
                self.target = target
                logger.info("Recording started")
                play_cue("start", s)
                return {"state": "recording", "result_id": self.result_id}

        # Currently recording -> stop and transcribe outside the state lock.
        return self.finish_recording(inject=inject, feedback=feedback)

    def _auto_stop(self) -> None:
        with self.state_lock:
            if self.state != "recording":
                return
        logger.info("Max recording duration reached, auto-stopping")
        self.finish_recording(inject=self._inject_default(), feedback=True)

    def finish_recording(self, inject: bool = True, feedback: bool = True) -> dict:
        try:
            return self._finish_recording(inject, feedback)
        finally:
            self._restart_if_microphone_stuck()

    def _finish_recording(self, inject: bool, feedback: bool) -> dict:
        with self.state_lock:
            if self.state != "recording":
                return {"state": self.state}
            self.state = "transcribing"
            self.state_since = time.time()
            target = self.target

        try:
            audio, duration = self.recorder.stop()
        except Exception as exc:
            with self.state_lock:
                self.state = "idle"
                self.last_error = str(exc)
            return {"state": "error", "message": str(exc)}

        s = load_settings()
        if duration < s.min_seconds:
            with self.state_lock:
                self.state = "idle"
                self.state_since = time.time()
            return {"state": "empty", "message": f"Recording too short ({duration:.2f}s)"}

        try:
            self.transcriber.settings = s  # live-update language/prompt from config.toml
            result = self.transcriber.transcribe_array(audio)
            text = result["text"]
            with self.state_lock:
                self.last_text = text
                self.last_error = None
                if text:
                    self.result_id += 1
                    self.result_target = target
                result_id = self.result_id
            logger.info("Transcribed (%.2fs audio, lang=%s): %s", duration, result.get("language"), text)
        except Exception as exc:
            logger.exception("Transcription failed")
            with self.state_lock:
                self.last_error = str(exc)
            if feedback:
                notify("Qwen Dictate — Transcription error", str(exc)[:160])
            play_cue("error", s)
            return {"state": "error", "message": f"Transcription failed: {exc}"}
        finally:
            with self.state_lock:
                self.state = "idle"
                self.state_since = time.time()

        if not text:
            if feedback:
                notify("Qwen Dictate", "No speech detected")
            play_cue("error", s)
            return {"state": "empty", "text": "", "duration": duration, "language": result.get("language")}

        inject_error = None
        delivery_error = None
        if inject:
            try:
                delivery.focus_target(target, self.presence)
                inject_text(text, s.paste_keys, s.auto_enter)
            except delivery.TargetError as exc:
                delivery_error = str(exc)
                logger.warning("Could not focus the dictation target: %s", delivery_error)
                try:
                    Clipboard().set(text)
                except Exception:
                    logger.exception("Could not copy the text to the clipboard")
                if feedback:
                    notify(
                        "Qwen Dictate — Original tab not available",
                        f"Text copied to the clipboard. {delivery_error}"[:180],
                    )
            except Exception as exc:
                inject_error = str(exc)
                logger.exception("Text injection failed")
                notify(
                    "Qwen Dictate — Paste error",
                    f"Text may be in the clipboard. Error: {str(exc)[:100]}",
                )

        play_cue("finish", s)
        if feedback and inject_error:
            notify("Qwen Dictate — Text not pasted", text[:80])

        return {
            "state": "done",
            "text": text,
            "duration": round(duration, 2),
            "language": result.get("language"),
            "injected": inject and inject_error is None and delivery_error is None,
            "result_id": result_id,
            "target": target,
            **({"inject_error": inject_error} if inject_error else {}),
            **({"delivery_error": delivery_error} if delivery_error else {}),
        }

    def cancel(self) -> dict:
        with self.state_lock:
            if self.state == "recording":
                self.recorder.cancel()
                self.state = "idle"
                self.state_since = time.time()
                logger.info("Recording cancelled")
                self._restart_if_microphone_stuck()
                return {"state": "idle", "cancelled": True}
            return {"state": self.state, "cancelled": False}


@asynccontextmanager
async def lifespan(app: FastAPI):
    service: DictationService = app.state.service
    threading.Thread(target=warmup_keyboard, daemon=True).start()
    threading.Thread(target=service.preload_model, daemon=True).start()
    threading.Thread(target=service.watch_unused_model, daemon=True).start()
    yield


app = FastAPI(title="qwen-dictate", lifespan=lifespan)
app.state.service = DictationService(load_settings())


@app.get("/health")
@app.get("/status")
def status():
    return app.state.service.status()


@app.get("/devices")
def devices():
    return {"devices": list_input_devices()}


@app.api_route("/toggle", methods=["GET", "POST"])
def toggle(
    payload: dict | None = Body(default=None),
    inject: bool | None = None,
    feedback: bool | None = None,
):
    payload = payload or {}
    if inject is None:
        inject = payload.get("inject")
    if feedback is None:
        feedback = payload.get("feedback")
    target = payload.get("target")
    return app.state.service.toggle(
        inject=inject, feedback=feedback, target=target if isinstance(target, dict) else None
    )


@app.post("/presence")
def presence(payload: dict = Body(...)):
    return app.state.service.update_presence(payload)


@app.post("/cancel")
def cancel():
    return app.state.service.cancel()


@app.post("/transcribe")
def transcribe(payload: dict = Body(...)):
    path = Path(payload.get("path", "")).expanduser()
    if not path.is_file():
        return {"error": f"File not found: {path}"}
    try:
        return app.state.service.transcriber.transcribe_file(path)
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def main() -> None:
    settings = app.state.service.settings
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="info")


if __name__ == "__main__":
    main()
