from __future__ import annotations

import hashlib
import math
import shutil
import struct
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

from .config import load_settings
from .ui_presets import TONE_PRESETS


def notify(title: str, body: str, timeout_ms: int = 2200) -> None:
    try:
        if sys.platform == "darwin":
            safe_title = title.replace('"', '\\"')
            safe_body = body.replace('"', '\\"')
            subprocess.Popen(
                [
                    "osascript",
                    "-e",
                    f'display notification "{safe_body}" with title "{safe_title}"',
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        elif shutil.which("notify-send"):
            subprocess.Popen(
                ["notify-send", "-a", "Qwen Dictate", "-u", "low", "-t", str(timeout_ms), title, body],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
    except Exception:
        pass


def _ensure_cue_wav(freqs: list[int]) -> Path:
    key = hashlib.md5(",".join(str(f) for f in freqs).encode()).hexdigest()[:8]
    path = Path(f"/tmp/qwen-dictate-cue-{key}.wav")
    if path.exists():
        return path
    rate = 16000
    samples: list[int] = []
    for freq in freqs:
        n = int(rate * 0.075)
        for i in range(n):
            fade = min(1.0, i / 200.0, (n - i) / 300.0)
            val = int(11000 * fade * math.sin(2 * math.pi * freq * i / rate))
            samples.append(val)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"".join(struct.pack("<h", s) for s in samples))
    return path


def _play_file(file_path: Path) -> bool:
    if not file_path.is_file():
        return False
    if sys.platform == "darwin":
        if shutil.which("afplay"):
            subprocess.Popen(["afplay", str(file_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        return False
    if shutil.which("pw-play"):
        subprocess.Popen(["pw-play", str(file_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    if shutil.which("paplay"):
        subprocess.Popen(["paplay", str(file_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    if shutil.which("ffplay"):
        subprocess.Popen(
            ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", str(file_path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    if shutil.which("aplay") and file_path.suffix.lower() == ".wav":
        subprocess.Popen(["aplay", "-q", str(file_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    return False


def play_cue(kind: str, settings: Any = None) -> None:
    """Play start/finish/error sound cue according to config.toml [sounds] settings."""
    s = settings if settings is not None else load_settings()
    if isinstance(s, bool):
        # Legacy call signature play_cue(kind, enabled_bool)
        if not s:
            return
        s = load_settings()

    if not s.sounds_enabled:
        return

    normalized = {"done": "finish", "stop": "finish"}.get(kind, kind)
    enabled_map = {
        "start": s.sound_on_start,
        "finish": s.sound_on_finish,
        "error": s.sound_on_error,
    }
    if not enabled_map.get(normalized, True):
        return

    custom_file = {
        "start": s.sound_start_file,
        "finish": s.sound_finish_file,
        "error": s.sound_error_file,
    }.get(normalized, "")
    if custom_file and custom_file.strip():
        p = Path(custom_file).expanduser()
        if _play_file(p):
            return

    preset_name = s.sound_tone_preset if s.sound_tone_preset in TONE_PRESETS else "default"
    freqs = TONE_PRESETS[preset_name].get(normalized, [880])
    try:
        _play_file(_ensure_cue_wav(freqs))
    except Exception:
        pass
