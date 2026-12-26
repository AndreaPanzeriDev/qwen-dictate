from __future__ import annotations

import time
from typing import Any

from . import gnome, warp
from .presence import PresenceRegistry


class TargetError(Exception):
    """The window/tab where the dictation started is gone or cannot be focused."""


def needs_target_delivery(target: Any) -> bool:
    return isinstance(target, dict) and bool(target.get("warp_session") or target.get("window_id"))


def _wait_until(check, timeout: float = 1.8) -> bool:
    deadline = time.monotonic() + timeout
    while True:
        try:
            if check():
                return True
        except Exception:
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)


def _warp_tab_focused(session: str, presence: PresenceRegistry | None) -> bool:
    available, info = gnome.query_focused_window()
    if available:
        if not info or not warp.is_warp_window(info):
            return False
        active = warp.active_session_uuid()
        if active is not None:
            return active == session
        return bool(presence is not None and presence.is_focused(session))
    # Without the GNOME helper, only the terminal's own focus reports can prove
    # that the Warp tab is focused.
    return bool(presence is not None and presence.is_focused(session))


def _focus_warp_tab(session: str, presence: PresenceRegistry | None) -> None:
    wanted = warp.normalize_session(session)
    if not wanted:
        raise TargetError("Invalid Warp tab id")
    alive_plugin = presence.is_alive(wanted) if presence is not None else False
    db_present = warp.session_present(wanted)
    if not alive_plugin and db_present is False:
        raise TargetError("The original Warp tab is no longer available")
    if not alive_plugin and db_present is None:
        raise TargetError("Cannot locate the original Warp tab")
    if not warp.is_running():
        raise TargetError("Warp is no longer running")
    if _warp_tab_focused(wanted, presence):
        return
    try:
        warp.open_session(wanted)
    except Exception as exc:
        raise TargetError(str(exc)) from exc
    if not _wait_until(lambda: _warp_tab_focused(wanted, presence)):
        raise TargetError("Could not focus the original Warp tab")
    time.sleep(0.12)


def _focus_window(window_id: int) -> None:
    available, info = gnome.query_focused_window()
    if available and info and info.get("id") == window_id:
        return
    if not available:
        raise TargetError("The GNOME window helper is not installed or not active")
    if not gnome.activate_window(window_id):
        raise TargetError("The original window is no longer available")
    if not _wait_until(lambda: (gnome.query_focused_window()[1] or {}).get("id") == window_id):
        raise TargetError("Could not focus the original window")
    time.sleep(0.12)


def focus_target(target: Any, presence: PresenceRegistry | None = None) -> None:
    """Bring the window/tab where dictation started back into focus."""
    if not isinstance(target, dict):
        return
    session = target.get("warp_session")
    if session:
        _focus_warp_tab(str(session), presence)
        return
    window_id = target.get("window_id")
    if window_id is not None:
        try:
            _focus_window(int(window_id))
        except (TypeError, ValueError) as exc:
            raise TargetError("Invalid window id") from exc
