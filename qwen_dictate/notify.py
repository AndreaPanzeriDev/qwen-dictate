from __future__ import annotations

import math
import shutil
import struct
import subprocess
import sys
import wave
from pathlib import Path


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


def _ensure_cue_wav(path: Path, freqs: list[int]) -> None:
    if path.exists():
        return
    rate = 16000
    samples: list[int] = []
    for freq in freqs:
        n = int(rate * 0.075)
        for i in range(n):
            fade = min(1.0, i / 200.0, (n - i) / 300.0)
            val = int(12000 * fade * math.sin(2 * math.pi * freq * i / rate))
            samples.append(val)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"".join(struct.pack("<h", s) for s in samples))


def play_cue(kind: str, enabled: bool = True) -> None:
    """Play a short non-blocking sound cue (start/stop/error/done)."""
    if not enabled:
        return
    player = None
    extra_args: list[str] = []
    if sys.platform == "darwin":
        sounds = {
            "start": "/System/Library/Sounds/Tink.aiff",
            "stop": "/System/Library/Sounds/Pop.aiff",
            "done": "/System/Library/Sounds/Glass.aiff",
            "error": "/System/Library/Sounds/Basso.aiff",
        }
        snd = sounds.get(kind, sounds["done"])
        if shutil.which("afplay") and Path(snd).exists():
            subprocess.Popen(["afplay", snd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return

    if shutil.which("pw-play"):
        player = "pw-play"
    elif shutil.which("paplay"):
        player = "paplay"
    elif shutil.which("aplay"):
        player = "aplay"
        extra_args = ["-q"]

    if not player:
        return

    freq_map = {
        "start": [660, 880],
        "stop": [880, 660],
        "done": [1046],
        "error": [300, 240],
    }
    wav_path = Path(f"/tmp/qwen-dictate-cue-{kind}.wav")
    try:
        _ensure_cue_wav(wav_path, freq_map.get(kind, [880]))
        subprocess.Popen(
            [player, *extra_args, str(wav_path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        pass
