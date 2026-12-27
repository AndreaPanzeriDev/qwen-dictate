"""Target capture and delivery on Linux/GNOME Wayland and Warp tabs."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from qwen_dictate import delivery, gnome, warp
from qwen_dictate.presence import PresenceRegistry

UUID_A = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
UUID_B = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
WARP_WINDOW = {
    "id": 5,
    "app": "dev.warp.Warp",
    "app_id": "dev.warp.Warp",
    "wm_class": "dev.warp.Warp",
    "pid": 4242,
    "title": "OpenCode",
}
TERMINAL_WINDOW = {
    "id": 8,
    "app": "org.gnome.Terminal",
    "app_id": "org.gnome.Terminal",
    "wm_class": "Gnome-terminal",
    "pid": 1234,
    "title": "bash",
}


class FakeClock:
    def __init__(self, now=100.0):
        self.now = now

    def __call__(self):
        return self.now


class PresenceTests(unittest.TestCase):
    def test_only_one_tab_is_focused_and_heartbeat_keeps_it_alive(self):
        clock = FakeClock()
        presence = PresenceRegistry(stale_after=5.0, clock=clock)
        presence.update(UUID_A, True, pid=1)
        presence.update(UUID_B, True, pid=2)
        self.assertEqual(presence.focused(), UUID_B)
        self.assertFalse(presence.is_focused(UUID_A))
        self.assertTrue(presence.is_alive(UUID_A))

        clock.now += 3.0
        presence.update(UUID_B, True, pid=2)
        clock.now += 3.0
        self.assertEqual(presence.focused(), UUID_B)
        self.assertTrue(presence.is_alive(UUID_B))
        self.assertFalse(presence.is_alive(UUID_A), "stale sessions expire")

    def test_blur_and_unregister(self):
        clock = FakeClock()
        presence = PresenceRegistry(clock=clock)
        presence.update(UUID_A, True, pid=1)
        presence.update(UUID_A, False, pid=1)
        self.assertIsNone(presence.focused())
        self.assertTrue(presence.is_alive(UUID_A))
        presence.update(UUID_A, False, pid=1, unregister=True)
        self.assertFalse(presence.is_alive(UUID_A))


class WarpTargetMatchingTests(unittest.TestCase):
    def test_statusline_matches_the_original_warp_tab(self):
        from qwen_dictate.statusline import is_dictation_target

        target = {"warp_session": UUID_A}
        self.assertTrue(is_dictation_target(target, {"WARP_TERMINAL_SESSION_UUID": UUID_A.upper()}))
        self.assertFalse(is_dictation_target(target, {"WARP_TERMINAL_SESSION_UUID": UUID_B}))
        self.assertFalse(is_dictation_target(target, {}))

    def test_reads_active_tab_uuid_from_warp_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "warp.sqlite"
            con = sqlite3.connect(db)
            con.executescript(
                """
                CREATE TABLE app (active_window_id INTEGER);
                CREATE TABLE windows (id INTEGER, active_tab_index INTEGER);
                CREATE TABLE tabs (id INTEGER, window_id INTEGER);
                CREATE TABLE pane_nodes (id INTEGER, tab_id INTEGER);
                CREATE TABLE pane_leaves (pane_node_id INTEGER, kind TEXT, is_focused BOOLEAN);
                CREATE TABLE terminal_panes (id INTEGER, uuid BLOB);
                """
            )
            con.execute("INSERT INTO app VALUES (1)")
            con.execute("INSERT INTO windows VALUES (1, 1)")
            con.executemany("INSERT INTO tabs VALUES (?, 1)", [(1,), (2,)])
            con.executemany("INSERT INTO pane_nodes VALUES (?, ?)", [(1, 1), (2, 2)])
            con.executemany(
                "INSERT INTO pane_leaves VALUES (?, 'terminal', 1)", [(1,), (2,)]
            )
            con.executemany(
                "INSERT INTO terminal_panes VALUES (?, ?)",
                [(1, bytes.fromhex(UUID_A)), (2, bytes.fromhex(UUID_B))],
            )
            con.commit()
            con.close()

            self.assertEqual(warp.active_session_uuid(db), UUID_B)
            self.assertTrue(warp.session_present(UUID_A, db))
            self.assertFalse(warp.session_present("c" * 32, db))


class DeliveryFocusTests(unittest.TestCase):
    def setUp(self):
        for target, name, value in (
            (delivery.time, "sleep", None),
            (warp, "is_running", True),
        ):
            patcher = mock.patch.object(target, name, return_value=value) if value is not None else mock.patch.object(target, name)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_warp_target_opens_the_original_tab_and_waits_for_focus(self):
        with mock.patch.object(warp, "session_present", return_value=True), \
                mock.patch.object(warp, "open_session") as open_session, \
                mock.patch.object(delivery, "_warp_tab_focused", side_effect=[False, True]):
            delivery.focus_target({"warp_session": UUID_A})
        open_session.assert_called_once_with(UUID_A)

    def test_already_focused_warp_tab_is_left_alone(self):
        presence = mock.Mock()
        presence.is_alive.return_value = True
        with mock.patch.object(warp, "session_present", return_value=True), \
                mock.patch.object(delivery, "_warp_tab_focused", return_value=True), \
                mock.patch.object(warp, "open_session") as open_session:
            delivery.focus_target({"warp_session": UUID_A}, presence)
        open_session.assert_not_called()

    def test_closed_warp_tab_raises_instead_of_pasting_elsewhere(self):
        with mock.patch.object(warp, "session_present", return_value=False):
            with self.assertRaises(delivery.TargetError):
                delivery.focus_target({"warp_session": UUID_A})

    def test_generic_window_is_activated_when_focus_moved(self):
        # First query says another window is focused; activation then reports success.
        with mock.patch.object(gnome, "query_focused_window", side_effect=[
            (True, {"id": 99}),
            (True, TERMINAL_WINDOW),
        ]), mock.patch.object(gnome, "activate_window", return_value=True) as activate:
            delivery.focus_target({"window_id": TERMINAL_WINDOW["id"]})
        activate.assert_called_once_with(TERMINAL_WINDOW["id"])

    def test_missing_window_raises(self):
        with mock.patch.object(gnome, "query_focused_window", return_value=(True, {"id": 99})), \
                mock.patch.object(gnome, "activate_window", return_value=False):
            with self.assertRaises(delivery.TargetError):
                delivery.focus_target({"window_id": 8})


class GnomeCallParsingTests(unittest.TestCase):
    def test_focused_window_json_is_parsed(self):
        completed = mock.Mock(returncode=0, stdout="('{\"id\": 7, \"app_id\": \"x\", \"pid\": 12}',)\n", stderr="")
        with mock.patch.object(gnome.shutil, "which", return_value="/usr/bin/gdbus"), \
                mock.patch.object(gnome.subprocess, "run", return_value=completed):
            available, info = gnome.query_focused_window()
        self.assertTrue(available)
        self.assertEqual(info, {"id": 7, "app_id": "x", "pid": 12})


class ServerTargetTests(unittest.TestCase):
    def setUp(self):
        from qwen_dictate import server
        from qwen_dictate.config import load_settings

        self.server = server
        self.service = server.DictationService(load_settings())
        self.service.recorder = mock.Mock(stuck=False)
        self.service.recorder.stop.return_value = ("audio", 5.0)
        self.service.transcriber = mock.Mock(is_loaded=True, load_error=None, device="cpu")
        self.service.transcriber.transcribe_array.return_value = {"text": "hello", "language": "English"}
        for target, name in ((server, "play_cue"), (server, "notify")):
            patcher = mock.patch.object(target, name)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_auto_target_uses_the_active_warp_tab(self):
        self.service.presence.update(UUID_A, True, pid=10)
        with mock.patch.object(gnome, "query_focused_window", return_value=(True, WARP_WINDOW)), \
                mock.patch.object(warp, "active_session_uuid", return_value=UUID_B):
            started = self.service.toggle(inject=False)
        self.assertEqual(started["state"], "recording")
        self.assertEqual(self.service.status()["target"], {"warp_session": UUID_B})

    def test_auto_target_falls_back_to_presence_when_warp_state_is_unavailable(self):
        self.service.presence.update(UUID_A, True, pid=10)
        with mock.patch.object(gnome, "query_focused_window", return_value=(True, WARP_WINDOW)), \
                mock.patch.object(warp, "active_session_uuid", return_value=None):
            self.service.toggle(inject=False)
        self.assertEqual(self.service.status()["target"], {"warp_session": UUID_A})

    def test_auto_target_uses_generic_window_when_another_app_is_focused(self):
        self.service.presence.update(UUID_A, True, pid=10)
        with mock.patch.object(gnome, "query_focused_window", return_value=(True, TERMINAL_WINDOW)):
            self.service.toggle(inject=False)
        self.assertEqual(
            self.service.status()["target"],
            {"window_id": 8, "app": "org.gnome.Terminal", "pid": 1234},
        )

    def test_auto_target_without_gnome_helper_uses_presence(self):
        self.service.presence.update(UUID_A, True, pid=10)
        with mock.patch.object(gnome, "query_focused_window", return_value=(False, None)):
            self.service.toggle(inject=False)
        self.assertEqual(self.service.status()["target"], {"warp_session": UUID_A})

    def test_targeted_delivery_focuses_before_pasting(self):
        target = {"warp_session": UUID_A}
        self.service.toggle(inject=False, target=target)
        with mock.patch.object(delivery, "focus_target") as focus, \
                mock.patch.object(self.server, "inject_text") as inject_text:
            done = self.service.toggle(inject=True)
        self.assertEqual(done["state"], "done")
        self.assertTrue(done["injected"])
        focus.assert_called_once_with(target, self.service.presence)
        inject_text.assert_called_once()

    def test_unavailable_target_copies_clipboard_and_does_not_paste(self):
        self.service.toggle(inject=False, target={"warp_session": UUID_A})
        clipboard = mock.Mock()
        with mock.patch.object(delivery, "focus_target", side_effect=delivery.TargetError("tab gone")), \
                mock.patch.object(self.server, "inject_text") as inject_text, \
                mock.patch.object(self.server, "Clipboard", return_value=clipboard):
            done = self.service.toggle(inject=True, feedback=True)
        self.assertFalse(done["injected"])
        self.assertEqual(done["delivery_error"], "tab gone")
        inject_text.assert_not_called()
        clipboard.set.assert_called_once_with("hello")
        self.server.notify.assert_called_once()


if __name__ == "__main__":
    unittest.main()
