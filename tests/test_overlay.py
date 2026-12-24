"""Run hotkey/qwen-dictate-overlay.lua against a fake Hammerspoon (needs the 'lupa' dev dependency)."""
import unittest
from pathlib import Path

try:
    from lupa.lua54 import LuaRuntime
except ImportError:
    LuaRuntime = None

MODULE = Path(__file__).resolve().parents[1] / "hotkey" / "qwen-dictate-overlay.lua"
UI = {
    "recording_bg": "#e11d48", "recording_fg": "#ffffff",
    "transcribing_bg": "#3b82f6", "transcribing_fg": "#eeeeee", "transcribing_icon": "•••",
}

FAKE_HS = """
local py = ...
hs = {
  application = { frontmostApplication = function()
    return { bundleID = function() return py.app end }
  end },
  osascript = { applescript = function(src)
    if py.tty then return true, py.tty end
    return false, nil
  end },
  execute = function(cmd) return py.ps(cmd) end,
  json = { decode = function(s) return s end },
  http = { asyncGet = function(url, headers, cb) py.pending = cb end },
  timer = {
    secondsSinceEpoch = function() return 1000 end,
    doEvery = function(s, fn) return { stop = function() end } end,
  },
  screen = { mainScreen = function()
    return { frame = function() return { x = 100, y = 25, w = 1000, h = 800 } end }
  end },
  canvas = { new = function(frame)
    local c = {}
    function c:level() end
    function c:behavior() end
    function c:replaceElements(box, text) py.badge = { frame = frame, box = box, text = text } end
    function c:show() end
    function c:delete() py.badge = nil end
    return c
  end },
}
"""


@unittest.skipIf(LuaRuntime is None, "lupa not installed")
class OverlayTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.app, self.tty, self.processes = "com.hnc.Discord", None, ""
        self.pending, self.badge = None, None
        self.lua.execute(FAKE_HS, self)
        self.overlay = self.lua.execute(MODULE.read_text(encoding="utf-8"))

    def ps(self, command):
        self.assertIn("-t ttys004", command)
        return self.processes

    def reply(self, state, code=200, since=935.5):
        callback, self.pending = self.pending, None
        callback(code, self.lua.table_from({"state": state, "state_since": since, "ui": UI}, recursive=True))

    def start(self):
        self.overlay.start("http://daemon")

    def in_terminal(self, processes, app="com.googlecode.iterm2"):
        self.app, self.tty, self.processes = app, "/dev/ttys004", processes

    def test_other_apps_show_timer_then_symbol_top_right(self):
        self.start()
        self.reply("recording")
        self.assertEqual((self.badge.text.text, self.badge.box.fillColor.hex), ("● 01:04", "#e11d48"))
        self.assertEqual((self.badge.frame.x + self.badge.frame.w, self.badge.frame.y), (1100 - 12, 25 + 12))
        self.start()
        self.reply("transcribing")
        self.assertEqual((self.badge.text.text, self.badge.box.fillColor.hex), ("•••", "#3b82f6"))
        self.assertEqual(self.badge.text.textColor.hex, "#eeeeee")

    def test_hidden_when_the_dictation_ends_or_the_daemon_is_gone(self):
        for end in (lambda: self.overlay.stop(), lambda: self.finish("idle", 200), lambda: self.finish("recording", -1)):
            self.start()
            self.reply("recording")
            self.assertIsNotNone(self.badge)
            end()
            self.assertIsNone(self.badge)

    def finish(self, state, code):
        self.start()
        self.reply(state, code)

    def test_late_reply_does_not_bring_the_badge_back(self):
        self.start()
        self.overlay.stop()
        self.reply("recording")
        self.assertIsNone(self.badge)

    def test_not_shown_where_the_tool_has_its_own_badge(self):
        for processes in ("Ss   login\nS    -zsh\nS+   claude\n", "S    -zsh\nR+   /Users/me/.opencode/bin/opencode \n"):
            self.in_terminal(processes)
            self.start()
            self.assertIsNone(self.pending)

    def test_shown_in_terminals_running_something_else(self):
        for processes in ("S+   -zsh\n", "S+   codex\n", "T    claude\nS+   -zsh\n"):
            self.in_terminal(processes)
            self.start()
            self.reply("recording")
            self.assertIsNotNone(self.badge, processes)

    def test_shown_when_the_terminal_cannot_be_inspected(self):
        self.in_terminal("S+   claude\n")
        self.tty = None
        self.start()
        self.assertIsNotNone(self.pending)


if __name__ == "__main__":
    unittest.main()
