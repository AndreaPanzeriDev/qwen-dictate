from __future__ import annotations

import os
import re
import shutil
import sqlite3
import subprocess
from pathlib import Path
from typing import Any

SESSION_RE = re.compile(r"^[0-9a-f]{32}$")


def state_db_path() -> Path:
    state_home = os.environ.get("XDG_STATE_HOME")
    base = Path(state_home) if state_home else Path.home() / ".local" / "state"
    return base / "warp-terminal" / "warp.sqlite"


def normalize_session(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    session = value.strip().lower().replace("-", "")
    return session if SESSION_RE.fullmatch(session) else None


def is_running() -> bool:
    """True when a Warp terminal process is alive in this session."""
    proc = Path("/proc")
    if not proc.is_dir():
        return bool(shutil.which("warp-terminal"))
    try:
        for entry in proc.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                comm = (entry / "comm").read_text(encoding="utf-8").strip().lower()
            except OSError:
                continue
            if comm in ("warp", "warp-terminal"):
                return True
    except OSError:
        pass
    return False


def is_warp_window(info: dict[str, Any] | None) -> bool:
    if not isinstance(info, dict):
        return False
    for field in ("app", "app_id", "wm_class"):
        value = info.get(field)
        if isinstance(value, str) and "warp" in value.lower():
            return True
    pid = info.get("pid")
    if isinstance(pid, int) and pid > 0:
        try:
            comm = Path(f"/proc/{pid}/comm").read_text(encoding="utf-8").strip().lower()
            if "warp" in comm:
                return True
            cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0", 1)[0].decode("utf-8", "replace")
            if "warp" in Path(cmdline).name.lower():
                return True
        except OSError:
            pass
    return False


def _connect(db_path: Path | None = None) -> sqlite3.Connection | None:
    path = db_path or state_db_path()
    if not path.is_file():
        return None
    try:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=0.15)
    except sqlite3.Error:
        return None


def active_session_uuid(db_path: Path | None = None) -> str | None:
    """Read the focused Warp tab UUID from Warp's local state (best effort)."""
    con = _connect(db_path)
    if con is None:
        return None
    try:
        row = con.execute("SELECT active_window_id FROM app LIMIT 1").fetchone()
        active_window = row[0] if row else None
        if active_window is not None:
            win = con.execute("SELECT active_tab_index FROM windows WHERE id = ?", (active_window,)).fetchone()
        else:
            win = con.execute("SELECT active_tab_index FROM windows ORDER BY id LIMIT 1").fetchone()
        if not win or win[0] is None:
            return None
        tab_index = int(win[0])
        if active_window is not None:
            tabs = [r[0] for r in con.execute("SELECT id FROM tabs WHERE window_id = ? ORDER BY id", (active_window,))]
        else:
            window_row = con.execute("SELECT id FROM windows ORDER BY id LIMIT 1").fetchone()
            if not window_row:
                return None
            tabs = [r[0] for r in con.execute("SELECT id FROM tabs WHERE window_id = ? ORDER BY id", (window_row[0],))]
        if tab_index < 0 or tab_index >= len(tabs):
            return None
        tab_id = tabs[tab_index]
        rows = list(
            con.execute(
                """
                SELECT tp.uuid
                FROM pane_nodes pn
                JOIN pane_leaves pl ON pl.pane_node_id = pn.id
                JOIN terminal_panes tp ON tp.id = pn.id
                WHERE pn.tab_id = ? AND pl.kind = 'terminal'
                ORDER BY pl.is_focused DESC, pn.id
                """,
                (tab_id,),
            )
        )
        if not rows:
            return None
        blob = rows[0][0]
        if isinstance(blob, (bytes, bytearray)) and len(blob) == 16:
            session = bytes(blob).hex()
        elif isinstance(blob, str):
            session = normalize_session(blob) or ""
        else:
            session = ""
        return session if SESSION_RE.fullmatch(session) else None
    except (sqlite3.Error, TypeError, ValueError):
        return None
    finally:
        con.close()


def session_present(session: str, db_path: Path | None = None) -> bool | None:
    """True/False if Warp state is readable, None when it cannot be read."""
    wanted = normalize_session(session)
    con = _connect(db_path)
    if con is None or not wanted:
        return None
    try:
        rows = list(con.execute("SELECT uuid FROM terminal_panes"))
        for row in rows:
            blob = row[0]
            value = ""
            if isinstance(blob, (bytes, bytearray)) and len(blob) == 16:
                value = bytes(blob).hex()
            elif isinstance(blob, str):
                value = normalize_session(blob) or ""
            if value == wanted:
                return True
        return False
    except sqlite3.Error:
        return None
    finally:
        con.close()


def open_session(session: str) -> None:
    """Ask Warp to switch to the tab with this session UUID."""
    wanted = normalize_session(session)
    if not wanted:
        raise RuntimeError("invalid Warp session id")
    url = f"warp://session/{wanted}"
    if shutil.which("xdg-open"):
        cmd = ["xdg-open", url]
    elif shutil.which("gio"):
        cmd = ["gio", "open", url]
    else:
        raise RuntimeError("Cannot open Warp tab: xdg-open/gio not found")
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2.0, check=False)
    except subprocess.TimeoutExpired:
        pass
    except OSError as exc:
        raise RuntimeError(f"Cannot open Warp tab: {exc}") from exc
