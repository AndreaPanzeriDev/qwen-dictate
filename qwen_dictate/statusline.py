from __future__ import annotations

import time
from typing import Any

from .config import load_settings, pretty_hotkey

RED = "\x1b[1;38;5;203m"
AMBER = "\x1b[1;38;5;214m"
RESET = "\x1b[0m"


def _fmt_elapsed(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 60:02d}:{s % 60:02d}"


def format_statusline(status: dict[str, Any], now: float | None = None, hotkey_label: str = "") -> str:
    """Format the recording indicator for Claude Code's statusLine (empty when idle)."""
    now = time.time() if now is None else now
    state = status.get("state", "idle")
    since = float(status.get("state_since") or now)
    elapsed = _fmt_elapsed(now - since)
    key = hotkey_label or "hotkey"

    if state == "recording":
        return f"{RED}● REC {elapsed}{RESET} {RED}dettatura attiva · premi {key} per fermare{RESET}"
    if state == "transcribing":
        return f"{AMBER}◐ Trascrizione Qwen in corso…{RESET}"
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

    line = format_statusline(data, hotkey_label=pretty_hotkey(settings.hotkey))
    if line:
        print(line)
    return 0
