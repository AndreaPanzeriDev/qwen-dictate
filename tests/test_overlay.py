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
    secondsSinceEpoch = function() return py.now end,
    doEvery = function(s, fn)
      local t = { fn = fn, stop = function(self) self.stopped = true end }
      if s < 0.1 then py.wave = t else py.poll = t end
      return t
    end,
  },
  screen = { mainScreen = function()
    return { frame = function() return { x = 100, y = 25, w = 1000, h = 800 } end }
  end },
  canvas = { new = function(frame)
    local c = {}
    function c:level() end
    function c:behavior() end
    function c:replaceElements(elements)
      for i, element in ipairs(elements) do c[i] = element end
      py.badge = { frame = frame, box = c[1], text = c[2], elements = c, count = #elements }
    end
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
        self.pending, self.badge, self.wave, self.now = None, None, None, 1000
        self.lua.execute(FAKE_HS, self)
        self.overlay = self.lua.execute(MODULE.read_text(encoding="utf-8"))

    def ps(self, command):
        self.assertIn("-t ttys004", command)
        return self.processes

    def reply(self, state, code=200, since=935.5):
        callback, self.pending = self.pending, None
        callback(code, self.lua.table_from({"state": state, "state_since": since, "ui": UI}, recursive=True))

    def overlay_refresh(self, state):
        self.poll.fn()
        self.reply(state)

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
        self.assertEqual(([e.text for e in self.dots()], self.badge.box.fillColor.hex), (["•"] * 3, "#3b82f6"))
        self.assertEqual(self.badge.text.textColor.hex, "#eeeeee")

    def dots(self):
        return [self.badge.elements[i] for i in range(2, self.badge.count + 1)]

    def heights(self, seconds):
        self.now = 1000 + seconds
        self.wave.fn()
        return [round(7 - dot.frame.y, 3) for dot in self.dots()]

    def test_dots_hop_one_after_the_other(self):
        self.start()
        self.reply("transcribing")
        frames = [self.heights(t / 100) for t in range(0, 110)]
        peaks = [max(range(len(frames)), key=lambda t: frames[t][dot]) for dot in range(3)]
        self.assertEqual(peaks, [25, 41, 57])  # hundredths of a second: a wave, not in unison
        self.assertEqual({max(f[dot] for f in frames) for dot in range(3)}, {6.0})
        self.assertGreaterEqual(min(min(f) for f in frames), 0)
        self.assertEqual(self.heights(1.05), [0, 0, 0])  # short rest before the next wave

    def test_wave_keeps_going_across_updates_and_stops_at_the_end(self):
        self.start()
        self.reply("transcribing")
        wave = self.wave
        self.assertEqual(self.heights(0.25)[0], 6.0)
        self.overlay_refresh("transcribing")
        self.assertIs(self.wave, wave)
        self.assertEqual(7 - self.dots()[0].frame.y, 6.0)
        self.overlay.stop()
        self.assertTrue(wave.stopped)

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

    def test_only_the_wave_is_shown_where_the_tool_has_its_own_badge(self):
        for processes in ("Ss   login\nS    -zsh\nS+   claude\n", "S    -zsh\nR+   /Users/me/.opencode/bin/opencode \n"):
            self.in_terminal(processes)
            self.start()
            self.reply("recording")
            self.assertIsNone(self.badge)
            self.overlay_refresh("transcribing")
            self.assertEqual(len(self.dots()), 3)
            self.overlay_refresh("idle")
            self.assertIsNone(self.badge)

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
        self.reply("recording")
        self.assertIsNotNone(self.badge)


if __name__ == "__main__":
    unittest.main()
