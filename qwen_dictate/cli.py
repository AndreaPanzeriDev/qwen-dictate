from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

from .config import load_settings, pretty_hotkey
from .notify import notify, play_cue
from .statusline import cli_statusline


def _http(method: str, path: str, payload: dict | None = None, timeout: float = 240.0) -> dict:
    settings = load_settings()
    url = settings.base_url + path
    data = json.dumps(payload or {}).encode("utf-8") if method in ("POST", "PUT") else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _try_start_service() -> bool:
    if sys.platform == "darwin":
        target = f"gui/{os.getuid()}/dev.andrea.qwen-dictate"
        rc = subprocess.run(["launchctl", "kickstart", "-k", target], capture_output=True).returncode
        return rc == 0
    return subprocess.run(["systemctl", "--user", "start", "qwen-dictate.service"], capture_output=True).returncode == 0


def cmd_toggle(args: argparse.Namespace) -> int:
    settings = load_settings()
    is_mac = sys.platform == "darwin"
    payload = {"inject": not is_mac, "feedback": not is_mac}
    try:
        resp = _http("POST", "/toggle", payload)
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        _try_start_service()
        msg = "Daemon unreachable, restarting it. Try again in a few seconds."
        if not is_mac:
            notify("Qwen Dictate", msg, timeout_ms=4000)
            play_cue("error", settings.sounds)
        print(f"qwen-dictate daemon unreachable ({exc}). {msg}", file=sys.stderr)
        return 1

    state = resp.get("state")
    if not is_mac:
        if state == "recording":
            if settings.notifications:
                notify("Qwen Dictate 🎙️", f"Recording… ({pretty_hotkey(settings.hotkey)} to stop)", timeout_ms=1500)
        elif state == "loading":
            notify("Qwen Dictate", "Model is loading, try again in a few seconds…")
        elif state == "busy":
            notify("Qwen Dictate", "Transcription already in progress…")
        elif state == "error":
            notify("Qwen Dictate — Error", resp.get("message", "Unknown error")[:160], timeout_ms=4000)

    print(json.dumps(resp, ensure_ascii=False))
    return 0 if state in ("recording", "done", "empty") else 1


def cmd_cancel(args: argparse.Namespace) -> int:
    resp = _http("POST", "/cancel", {})
    print(json.dumps(resp, ensure_ascii=False))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    try:
        resp = _http("GET", "/status", timeout=5)
    except Exception as exc:
        print(json.dumps({"status": "unreachable", "error": str(exc)}))
        return 1
    print(json.dumps(resp, indent=2, ensure_ascii=False))
    return 0 if resp.get("model_loaded") or resp.get("model_unloaded") else 1


def cmd_devices(args: argparse.Namespace) -> int:
    try:
        resp = _http("GET", "/devices", timeout=10)
        devices = resp.get("devices", [])
    except Exception:
        from .audio import list_input_devices

        devices = list_input_devices()
    for d in devices:
        print(f"{d['index']:>3}: {d['name']} (channels={d['max_input_channels']}, rate={d['default_samplerate']:.0f})")
    return 0


def cmd_transcribe(args: argparse.Namespace) -> int:
    path = Path(args.file).expanduser().resolve()
    if not path.is_file():
        print(f"File not found: {path}", file=sys.stderr)
        return 1
    resp = _http("POST", "/transcribe", {"path": str(path)}, timeout=300)
    if "error" in resp:
        print(resp["error"], file=sys.stderr)
        return 1
    print(resp.get("text", ""))
    return 0


def _check_gnome_hotkey() -> tuple[bool, str]:
    gsettings = shutil.which("gsettings")
    if not gsettings:
        return False, "gsettings not installed"
    out = subprocess.run(
        [gsettings, "get", "org.gnome.settings-daemon.plugins.media-keys", "custom-keybindings"],
        capture_output=True,
        text=True,
    ).stdout.strip()
    if out in ("", "@as []", "[]"):
        return False, "No GNOME custom shortcut found"
    import ast

    try:
        paths = ast.literal_eval(out.replace("@as ", ""))
    except Exception:
        return False, f"Unrecognized custom-keybindings format: {out}"
    for p in paths:
        c = subprocess.run(
            [gsettings, "get", f"org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:{p}", "command"],
            capture_output=True,
            text=True,
        ).stdout
        if "qwen-dictate" in c:
            b = subprocess.run(
                [gsettings, "get", f"org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:{p}", "binding"],
                capture_output=True,
                text=True,
            ).stdout.strip()
            return True, f"GNOME shortcut {b} -> {c.strip()}"
    return False, "qwen-dictate shortcut not found in GNOME custom-keybindings"


def cmd_doctor(args: argparse.Namespace) -> int:
    ok = True

    def check(label: str, passed: bool, detail: str = "") -> None:
        nonlocal ok
        icon = "OK" if passed else "FAIL"
        print(f"[{icon}] {label}" + (f": {detail}" if detail else ""))
        if not passed:
            ok = False

    check("Supported OS", sys.platform in ("linux", "darwin"), sys.platform)
    check("Python >= 3.11", sys.version_info >= (3, 11), sys.version.split()[0])

    try:
        import torch

        if torch.cuda.is_available():
            dev_info = f"CUDA available ({torch.cuda.get_device_name(0)})"
        elif getattr(torch.backends, "mps", None) is not None and torch.backends.mps.is_available():
            dev_info = "Apple Metal (MPS) available"
        else:
            dev_info = "CPU only"
        check("PyTorch / accelerator", True, dev_info)
    except Exception as exc:
        check("PyTorch / accelerator", False, str(exc))

    try:
        import sounddevice as sd

        idx = sd.default.device[0]
        info = sd.query_devices(idx if idx is not None and idx >= 0 else None)
        name = info["name"] if isinstance(info, dict) or hasattr(info, "get") else str(info)
        check("Default microphone", True, str(name))
    except Exception as exc:
        check("Default microphone", False, str(exc))

    if sys.platform == "linux":
        uinput_ok = os.path.exists("/dev/uinput") and os.access("/dev/uinput", os.W_OK)
        check("/dev/uinput writable (to simulate Ctrl+Shift+V)", uinput_ok, "/dev/uinput")
        check("Clipboard utility", bool(shutil.which("wl-copy") or shutil.which("xclip")), "wl-copy or xclip")
        from . import gnome, warp

        available, info = gnome.query_focused_window()
        if available:
            name = (info or {}).get("title") or (info or {}).get("app_id") or "no focused window"
            check("GNOME window helper", True, f"focused: {name}")
        else:
            check(
                "GNOME window helper",
                False,
                "log out and back in once after setup so the bundled extension loads",
            )
        db = warp.state_db_path()
        if db.is_file():
            session = warp.active_session_uuid()
            check("Warp tab state", bool(session), session or "could not read the active tab")
        if (os.environ.get("XDG_CURRENT_DESKTOP") or "").lower().find("gnome") >= 0 or sys.platform == "linux":
            found, detail = _check_gnome_hotkey()
            check("GNOME shortcut", found, detail)

    try:
        st = _http("GET", "/status", timeout=5)
        check("Daemon reachable", True, f"state={st['state']} model_loaded={st['model_loaded']} device={st['device']}"
              + (" (model unloaded while unused)" if st.get("model_unloaded") else ""))
        if st.get("load_error"):
            check("Model loading", False, st["load_error"])
    except Exception as exc:
        check("Daemon reachable", False, str(exc))

    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="qwen-dictate", description="Local Qwen3-ASR push/toggle dictation")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("toggle", help="Start, or stop and transcribe, the dictation (used by the hotkey)").set_defaults(func=cmd_toggle)
    sub.add_parser("cancel", help="Cancel the current recording without transcribing").set_defaults(func=cmd_cancel)
    sub.add_parser("status", help="Show the daemon status").set_defaults(func=cmd_status)
    sub.add_parser("devices", help="List available microphones").set_defaults(func=cmd_devices)
    tr = sub.add_parser("transcribe", help="Transcribe an audio file using the daemon's already loaded model")
    tr.add_argument("file", help="Path to the WAV/audio file")
    tr.set_defaults(func=cmd_transcribe)
    sub.add_parser("doctor", help="Diagnose GPU, microphone, hotkey and daemon").set_defaults(func=cmd_doctor)
    sub.add_parser("statusline", help="Print the indicator for Claude Code's statusLine").set_defaults(func=lambda args: cli_statusline())
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
