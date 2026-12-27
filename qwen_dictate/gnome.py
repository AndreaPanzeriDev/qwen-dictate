from __future__ import annotations

import ast
import json
import shutil
import subprocess
from typing import Any

DEST = "org.gnome.Shell"
OBJECT_PATH = "/org/gnome/shell/extensions/QwenDictate"
INTERFACE = "org.qwen_dictate.WindowControl"


def _call(method: str, *args: str, timeout: float = 0.8) -> tuple[bool, Any]:
    gdbus = shutil.which("gdbus")
    if not gdbus:
        return False, None
    cmd = [
        gdbus,
        "call",
        "--session",
        "--dest",
        DEST,
        "--object-path",
        OBJECT_PATH,
        "--method",
        f"{INTERFACE}.{method}",
        *args,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return False, None
    if proc.returncode != 0:
        return False, None
    try:
        parsed = ast.literal_eval(proc.stdout.strip())
    except (SyntaxError, ValueError):
        return False, None
    if not isinstance(parsed, tuple) or not parsed:
        return False, None
    return True, parsed[0]


def query_focused_window() -> tuple[bool, dict[str, Any] | None]:
    """Return (helper_available, focused_window_info).

    The helper is a small bundled GNOME Shell extension: GNOME Wayland does not
    expose the focused window to unprivileged processes any other way.
    """
    ok, raw = _call("GetFocusedWindow")
    if not ok:
        return False, None
    if not isinstance(raw, str):
        return True, None
    try:
        data = json.loads(raw)
    except ValueError:
        return True, None
    if not isinstance(data, dict) or data.get("id") is None:
        return True, None
    try:
        data["id"] = int(data["id"])
    except (TypeError, ValueError):
        return True, None
    if data.get("pid") is not None:
        try:
            data["pid"] = int(data["pid"])
        except (TypeError, ValueError):
            data["pid"] = None
    return True, data


def get_focused_window() -> dict[str, Any] | None:
    return query_focused_window()[1]


def activate_window(window_id: int, timeout: float = 0.8) -> bool:
    ok, value = _call("ActivateWindow", str(int(window_id)), timeout=timeout)
    return bool(ok and value is True)
