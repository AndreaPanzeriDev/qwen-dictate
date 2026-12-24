from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time


# Claude Code folds a single paste of more than 800 characters into a
# "[Pasted text]" chip: deliver longer text as several smaller pastes.
MAX_PART = 500


def split_text(text: str, max_part: int = MAX_PART) -> list[str]:
    """Split at spaces (or anywhere when there are none) without losing characters."""
    parts = []
    while len(text) > max_part:
        cut = text.rfind(" ", 1, max_part)
        if cut == -1:
            cut = max_part
        parts.append(text[:cut])
        text = text[cut:]
    parts.append(text)
    return parts


class Clipboard:
    """Cross-platform clipboard text save/set with Linux Wayland & X11 support."""

    def __init__(self) -> None:
        self.is_wayland = bool(os.environ.get("WAYLAND_DISPLAY")) and bool(shutil.which("wl-copy"))

    def get(self) -> str | None:
        try:
            if sys.platform == "darwin":
                out = subprocess.run(["pbpaste"], capture_output=True, timeout=2)
            elif self.is_wayland and shutil.which("wl-paste"):
                out = subprocess.run(["wl-paste", "--no-newline"], capture_output=True, timeout=2)
            elif shutil.which("xclip"):
                out = subprocess.run(["xclip", "-selection", "clipboard", "-o"], capture_output=True, timeout=2)
            else:
                return None
            if out.returncode != 0:
                return None
            return out.stdout.decode("utf-8", errors="replace")
        except Exception:
            return None

    def set(self, text: str) -> None:
        if sys.platform == "darwin":
            cmd = ["pbcopy"]
        elif self.is_wayland:
            cmd = ["wl-copy"]
        elif shutil.which("xclip"):
            cmd = ["xclip", "-selection", "clipboard"]
        elif shutil.which("xsel"):
            cmd = ["xsel", "--clipboard", "--input"]
        else:
            raise RuntimeError("No clipboard utility found (need wl-copy or xclip)")
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            assert proc.stdin is not None
            proc.stdin.write(text.encode("utf-8"))
            proc.stdin.close()
            # On Wayland wl-copy forks a background process to serve the selection;
            # never block/fail the dictation on clipboard handoff timing.
            proc.wait(timeout=0.6)
        except subprocess.TimeoutExpired:
            pass
        except BrokenPipeError:
            pass


class LinuxUInputKeyboard:
    """Virtual keyboard over /dev/uinput: works on both Wayland and X11."""

    def __init__(self) -> None:
        from evdev import UInput, ecodes

        self.ecodes = ecodes
        keys = {
            ecodes.KEY_LEFTCTRL,
            ecodes.KEY_RIGHTCTRL,
            ecodes.KEY_LEFTSHIFT,
            ecodes.KEY_RIGHTSHIFT,
            ecodes.KEY_LEFTALT,
            ecodes.KEY_RIGHTALT,
            ecodes.KEY_LEFTMETA,
            ecodes.KEY_V,
            ecodes.KEY_ENTER,
            ecodes.KEY_KPENTER,
        }
        for ch in "abcdefghijklmnopqrstuvwxyz":
            keys.add(getattr(ecodes, f"KEY_{ch.upper()}"))
        self.ui = UInput({ecodes.EV_KEY: sorted(keys)}, name="qwen-dictate-virtual-keyboard", vendor=0x1D6B, product=0x0104, version=1)
        # Give udev/libinput/compositor a moment to register the virtual keyboard on first creation.
        time.sleep(0.8)

    def key_code(self, name: str) -> int:
        mapping = {
            "ctrl": self.ecodes.KEY_LEFTCTRL,
            "control": self.ecodes.KEY_LEFTCTRL,
            "shift": self.ecodes.KEY_LEFTSHIFT,
            "alt": self.ecodes.KEY_LEFTALT,
            "super": self.ecodes.KEY_LEFTMETA,
            "meta": self.ecodes.KEY_LEFTMETA,
            "cmd": self.ecodes.KEY_LEFTMETA,
            "enter": self.ecodes.KEY_ENTER,
            "return": self.ecodes.KEY_ENTER,
        }
        name = name.lower().strip()
        if name in mapping:
            return mapping[name]
        return getattr(self.ecodes, f"KEY_{name.upper()}")

    def send_combo(self, combo: str) -> None:
        parts = [p.strip() for p in combo.lower().split("+") if p.strip()]
        codes = [self.key_code(p) for p in parts]
        self.press_codes(codes)

    def press_codes(self, codes: list[int]) -> None:
        from evdev import ecodes

        for code in codes:
            self.ui.write(ecodes.EV_KEY, code, 1)
            self.ui.syn()
            time.sleep(0.012)
        for code in reversed(codes):
            self.ui.write(ecodes.EV_KEY, code, 0)
            self.ui.syn()
            time.sleep(0.012)


_keyboard: LinuxUInputKeyboard | None = None
_keyboard_lock = threading.Lock()


def _get_linux_keyboard() -> LinuxUInputKeyboard:
    global _keyboard
    with _keyboard_lock:
        if _keyboard is None:
            _keyboard = LinuxUInputKeyboard()
        return _keyboard


def warmup_keyboard() -> None:
    """Create the virtual uinput keyboard ahead of time so the first paste is instant."""
    if sys.platform != "linux":
        return
    try:
        _get_linux_keyboard()
    except Exception:
        pass


def _send_paste_keystroke_linux(paste_keys: str) -> None:
    # Prefer the built-in persistent uinput keyboard (no external daemon needed).
    try:
        _get_linux_keyboard().send_combo(paste_keys)
        return
    except Exception as uinput_exc:
        uinput_error = uinput_exc

    # Fallbacks: ydotool (Wayland/X11) or xdotool (X11).
    if shutil.which("ydotool"):
        key_map = {"ctrl": 29, "shift": 42, "alt": 56, "super": 125, "v": 47}
        args = []
        codes = []
        for token in paste_keys.lower().split("+"):
            token = token.strip()
            if token not in key_map:
                continue
            code = key_map[token]
            args.append(f"{code}:1")
            codes.insert(0, f"{code}:0")
        subprocess.run(["ydotool", "key", *(args + codes)], check=True, timeout=3)
        return
    if shutil.which("xdotool"):
        subprocess.run(["xdotool", "key", "--clearmodifiers", paste_keys], check=True, timeout=3)
        return
    raise RuntimeError(f"Cannot simulate paste keystroke (/dev/uinput error: {uinput_error})")


def _send_paste_keystroke_macos(paste_keys: str) -> None:
    # Convert e.g. "cmd+v" to AppleScript keystroke expression.
    tokens = [t.strip().lower() for t in paste_keys.split("+") if t.strip()]
    modifiers = []
    key = "v"
    for tok in tokens:
        if tok in ("cmd", "command", "meta", "super"):
            modifiers.append("command down")
        elif tok == "shift":
            modifiers.append("shift down")
        elif tok in ("ctrl", "control"):
            modifiers.append("control down")
        elif tok == "alt":
            modifiers.append("option down")
        else:
            key = tok
    using = " using {" + ", ".join(modifiers) + "}" if modifiers else ""
    script = f'tell application "System Events" to keystroke "{key}"{using}'
    subprocess.run(["osascript", "-e", script], check=True, timeout=4)


def inject_text(text: str, paste_keys: str, auto_enter: bool = False) -> None:
    """Paste text into the currently focused input and restore the previous clipboard."""
    if not text:
        return
    clipboard = Clipboard()
    previous = clipboard.get()
    parts = split_text(text)
    for i, part in enumerate(parts):
        if i > 0:
            time.sleep(0.25)  # let the app read the previous part from the clipboard
        clipboard.set(part)
        time.sleep(0.1)
        if sys.platform == "darwin":
            _send_paste_keystroke_macos(paste_keys)
        else:
            _send_paste_keystroke_linux(paste_keys)

    if auto_enter:
        time.sleep(0.15)
        if sys.platform == "darwin":
            subprocess.run(
                ["osascript", "-e", 'tell application "System Events" to key code 36'],
                check=True,
                timeout=4,
            )
        else:
            kb = _get_linux_keyboard()
            kb.press_codes([kb.key_code("enter")])

    if previous is not None and previous != parts[-1]:
        def restore() -> None:
            try:
                if clipboard.get() == parts[-1]:
                    clipboard.set(previous)
            except Exception:
                pass

        timer = threading.Timer(1.5, restore)
        timer.daemon = True
        timer.start()
