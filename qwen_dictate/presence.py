from __future__ import annotations

import threading
import time
from typing import Any, Callable


STALE_AFTER = 5.0


class PresenceRegistry:
    """Tracks OpenCode/terminal sessions that report which Warp tab is focused."""

    def __init__(self, stale_after: float = STALE_AFTER, clock: Callable[[], float] = time.time) -> None:
        self.stale_after = stale_after
        self._clock = clock
        self._lock = threading.Lock()
        self._sessions: dict[str, dict[str, Any]] = {}

    def _prune(self, now: float) -> None:
        for key, entry in list(self._sessions.items()):
            if now - float(entry.get("last_seen", 0.0)) > self.stale_after:
                del self._sessions[key]

    def update(
        self,
        warp_session: str,
        focused: bool,
        pid: int | None = None,
        unregister: bool = False,
    ) -> None:
        key = str(warp_session).strip().lower()
        if not key:
            return
        now = self._clock()
        with self._lock:
            self._prune(now)
            if unregister:
                self._sessions.pop(key, None)
                return
            entry = self._sessions.setdefault(key, {"focused": False, "focused_at": 0.0})
            entry["last_seen"] = now
            entry["pid"] = pid
            if focused:
                if not entry.get("focused"):
                    entry["focused_at"] = now
                entry["focused"] = True
                # Only one terminal tab can have the keyboard focus.
                for other, value in self._sessions.items():
                    if other != key:
                        value["focused"] = False
            else:
                entry["focused"] = False
            self._sessions[key] = entry

    def focused(self) -> str | None:
        now = self._clock()
        with self._lock:
            self._prune(now)
            active = [(key, value) for key, value in self._sessions.items() if value.get("focused")]
            if not active:
                return None
            active.sort(key=lambda item: float(item[1].get("focused_at", 0.0)), reverse=True)
            return active[0][0]

    def is_alive(self, warp_session: str) -> bool:
        key = str(warp_session).strip().lower()
        now = self._clock()
        with self._lock:
            self._prune(now)
            return key in self._sessions

    def is_focused(self, warp_session: str) -> bool:
        return self.focused() == str(warp_session).strip().lower()

    def snapshot(self) -> dict[str, dict[str, Any]]:
        now = self._clock()
        with self._lock:
            self._prune(now)
            return {key: dict(value) for key, value in self._sessions.items()}
