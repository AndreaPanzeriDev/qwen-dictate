"""Shared badge style presets and formatting (single source for OpenCode TUI and Claude Code statusLine)."""
from __future__ import annotations

# All characters here occupy exactly 1 terminal cell.
TRANSCRIBING_STYLES: dict[str, list[str]] = {
    # 3-bar voice equalizer wave (default)
    "wave": ["▂▂▂", "▂▄▂", "▄▆▄", "▆█▆", "▅▇▅", "▃▅▃", "▂▂▂"],
    # Three chasing dots
    "dots": ["●○○", "○●○", "○○●", "○●○"],
    # Single breathing/pulsing dot
    "pulse": ["◌", "◍", "●", "◍"],
    # Quarter-arc circle
    "circle": ["◐", "◓", "◑", "◒"],
    # Classic braille spinner
    "braille": ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"],
}

# Tone presets for synthesized start/finish cues (lists of frequencies in Hz).
TONE_PRESETS: dict[str, dict[str, list[int]]] = {
    "default": {"start": [660, 880], "finish": [880, 660], "error": [300, 240]},
    "chime": {"start": [784, 1046], "finish": [1046, 784], "error": [330, 262]},
    "soft": {"start": [440, 554], "finish": [554, 440], "error": [220, 185]},
    "pop": {"start": [880, 1174], "finish": [1174], "error": [196]},
}

DEFAULT_UI = {
    "recording_bg": "#e11d48",
    "recording_fg": "#ffffff",
    "transcribing_bg": "#3b82f6",
    "transcribing_fg": "#ffffff",
    "transcribing_style": "wave",
}


def get_style_frames(style: str) -> list[str]:
    return list(TRANSCRIBING_STYLES.get(style, TRANSCRIBING_STYLES["wave"]))


def center_field(text: str, inner_width: int = 7) -> str:
    """Center text inside inner_width columns using plain spaces."""
    gap = max(0, inner_width - len(text))
    left = gap // 2
    right = gap - left
    return " " * left + text + " " * right


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    """Convert '#rrggbb' (or 'rrggbb') to RGB tuple; defaults to white on invalid input."""
    value = (hex_color or "").strip().lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    if len(value) != 6:
        return (255, 255, 255)
    try:
        return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)
    except ValueError:
        return (255, 255, 255)


def ansi_badge(text: str, bg_hex: str, fg_hex: str) -> str:
    br, bg, bb = hex_to_rgb(bg_hex)
    fr, fg, fb = hex_to_rgb(fg_hex)
    return f"\x1b[48;2;{br};{bg};{bb}m\x1b[38;2;{fr};{fg};{fb}m{text}\x1b[0m"
