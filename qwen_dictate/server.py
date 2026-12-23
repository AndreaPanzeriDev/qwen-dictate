from __future__ import annotations

import logging
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import Body, FastAPI

from .audio import Recorder, list_input_devices
from .config import Settings, load_settings, pretty_hotkey
from .engine import Transcriber
from .inject import inject_text, warmup_keyboard
from .notify import notify, play_cue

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

    def preload_model(self) -> None:
        try:
            self.transcriber.load()
            logger.info("Model %s loaded on %s (%s)", self.settings.model_id, self.transcriber.device, self.transcriber.dtype)
        except Exception:
            logger.exception("Failed to load model")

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
                "model_id": self.settings.model_id,
                "device": self.transcriber.device,
                "load_error": self.transcriber.load_error,
                "last_error": self.last_error,
                "last_text": self.last_text,
                "language_setting": self.settings.language,
                "hotkey_label": pretty_hotkey(self.settings.hotkey),
                "ui": load_settings().ui_dict(),
            }

    def toggle(self, inject: bool | None = None, feedback: bool | None = None) -> dict:
        inject = self._inject_default() if inject is None else inject
        feedback = True if feedback is None else feedback

        with self.state_lock:
            if self.state == "transcribing":
                return {"state": "busy", "message": "Transcription already in progress"}
            if self.state == "idle":
                if not self.transcriber.is_loaded:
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
                        notify("Qwen Dictate — Errore microfono", str(exc))
                    play_cue("error", s)
                    return {"state": "error", "message": f"Cannot open microphone: {exc}"}
                self.state = "recording"
                self.state_since = time.time()
                self.last_error = None
                logger.info("Recording started")
                play_cue("start", s)
                return {"state": "recording"}

        # Currently recording -> stop and transcribe outside the state lock.
        return self.finish_recording(inject=inject, feedback=feedback)

    def _auto_stop(self) -> None:
        with self.state_lock:
            if self.state != "recording":
                return
        logger.info("Max recording duration reached, auto-stopping")
        self.finish_recording(inject=self._inject_default(), feedback=True)

    def finish_recording(self, inject: bool = True, feedback: bool = True) -> dict:
        with self.state_lock:
            if self.state != "recording":
                return {"state": self.state}
            self.state = "transcribing"
            self.state_since = time.time()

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
            logger.info("Transcribed (%.2fs audio, lang=%s): %s", duration, result.get("language"), text)
        except Exception as exc:
            logger.exception("Transcription failed")
            with self.state_lock:
                self.last_error = str(exc)
            if feedback:
                notify("Qwen Dictate — Errore trascrizione", str(exc)[:160])
            play_cue("error", s)
            return {"state": "error", "message": f"Transcription failed: {exc}"}
        finally:
            with self.state_lock:
                self.state = "idle"
                self.state_since = time.time()

        if not text:
            if feedback:
                notify("Qwen Dictate", "Nessun parlato rilevato")
            play_cue("error", s)
            return {"state": "empty", "text": "", "duration": duration, "language": result.get("language")}

        inject_error = None
        if inject:
            try:
                inject_text(text, s.paste_keys, s.auto_enter, keep_clipboard=len(text) > 750)
            except Exception as exc:
                inject_error = str(exc)
                logger.exception("Text injection failed")
                notify(
                    "Qwen Dictate — Errore incolla",
                    f"Testo negli appunti? Errore: {str(exc)[:100]}",
                )

        # On very long dictations keep the text in the clipboard so Claude Code's
        # "paste again to expand" works if the paste was folded into a chip.
        long_text = len(text) > 750
        if long_text and not inject_error:
            notify("Qwen Dictate", "Testo lungo (>750 caratteri): se incollato come chip, ripremi Ctrl+Shift+V per espanderlo", timeout_ms=4500)

        play_cue("finish", s)
        if feedback and inject_error:
            notify("Qwen Dictate — Testo non incollato", text[:80])

        return {
            "state": "done",
            "text": text,
            "duration": round(duration, 2),
            "language": result.get("language"),
            "injected": inject and inject_error is None,
            **({"inject_error": inject_error} if inject_error else {}),
        }

    def cancel(self) -> dict:
        with self.state_lock:
            if self.state == "recording":
                self.recorder.cancel()
                self.state = "idle"
                self.state_since = time.time()
                logger.info("Recording cancelled")
                return {"state": "idle", "cancelled": True}
            return {"state": self.state, "cancelled": False}


@asynccontextmanager
async def lifespan(app: FastAPI):
    service: DictationService = app.state.service
    threading.Thread(target=warmup_keyboard, daemon=True).start()
    threading.Thread(target=service.preload_model, daemon=True).start()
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
    return app.state.service.toggle(inject=inject, feedback=feedback)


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
