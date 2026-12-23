from __future__ import annotations

import time
from typing import Any

from .config import load_settings

# ANSI background/foreground badges (language-neutral: dot+timer and spinner only).
RED_BADGE = "\x1b[41;97m"
AMBER_BADGE = "\x1b[43;30m"
RESET = "\x1b[0m"

# Short braille sequence that advances nicely on Claude Code's 1-second statusLine refresh.
SPINNER_FRAMES = ("⠋", "⠙", "⠸", "⠴", "⠦", "⠇")


def _fmt_elapsed(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 60:02d}:{s % 60:02d}"


def format_statusline(status: dict[str, Any], now: float | None = None) -> str:
    """Format the recording indicator for Claude Code's statusLine (empty when idle)."""
    now = time.time() if now is None else now
    state = status.get("state", "idle")
    since = float(status.get("state_since") or now)
    elapsed = _fmt_elapsed(now - since)

    if state == "recording":
        # Inner label "● MM:SS" is 7 columns; badge with outer padding is 9 columns.
        return f"{RED_BADGE} ● {elapsed} {RESET}"
    if state == "transcribing":
        frame = SPINNER_FRAMES[int(now) % len(SPINNER_FRAMES)]
        # Match the exact 9-column badge width of " ● MM:SS " so the badge never resizes.
        return f"{AMBER_BADGE}    {frame}    {RESET}"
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

    line = format_statusline(data)
    if line:
        print(line)
    return 0
