from __future__ import annotations

import time
from typing import Any

from .config import Settings, load_settings
from .ui_presets import DEFAULT_UI, ansi_badge, center_field


# Claude Code redraws the status line once per second: one step of the wave each time.
WAVE_FRAMES = ("• . .", ". • .", ". . •")


def _fmt_elapsed(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 60:02d}:{s % 60:02d}"


def format_statusline(status: dict[str, Any], now: float | None = None, settings: Settings | None = None) -> str:
    """Format the recording indicator for Claude Code's statusLine (empty when idle)."""
    now = time.time() if now is None else now
    s = settings if settings is not None else load_settings()
    state = status.get("state", "idle")
    since = float(status.get("state_since") or now)
    elapsed = _fmt_elapsed(now - since)
    inner_width = len(f"● {elapsed}")  # 7 for MM:SS, grows automatically for HH:MM:SS

    if state == "recording":
        return ansi_badge(f" ● {elapsed} ", s.recording_bg, s.recording_fg)
    if state == "transcribing":
        icon = s.transcribing_icon
        if icon == DEFAULT_UI["transcribing_icon"]:  # a custom symbol stays as chosen
            icon = WAVE_FRAMES[max(0, int(now - since)) % len(WAVE_FRAMES)]
        inner = center_field(icon, inner_width)
        return ansi_badge(f" {inner} ", s.transcribing_bg, s.transcribing_fg)
    return ""


def cli_statusline() -> int:
    """Entry point for Claude Code statusLine (reads stdin JSON, queries daemon, prints line)."""
    import json
    import sys
    import urllib.request

    if not sys.stdin.isatty():
        try:
            sys.stdin.read()
        except Exception:
            pass

    settings = load_settings()
    try:
        with urllib.request.urlopen(settings.base_url + "/status", timeout=0.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return 0

    line = format_statusline(data, settings=settings)
    if line:
        print(line)
    return 0
