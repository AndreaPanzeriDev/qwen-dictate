"""Run hotkey/qwen-dictate.lua against a fake Hammerspoon (needs the 'lupa' dev dependency)."""
import json
import re
import unittest
from pathlib import Path

try:
    from lupa.lua54 import LuaRuntime
except ImportError:
    LuaRuntime = None

ITERM = "com.googlecode.iterm2"
MODULE = Path(__file__).resolve().parents[1] / "hotkey" / "qwen-dictate.lua"

FAKE_HS = """
local py = ...
local function timer(fn) local t = { fn = fn }; function t:stop() t.stopped = true end; return t end
hs = {
  application = { frontmostApplication = function()
    return { bundleID = function() return py.app end }
  end },
  osascript = { applescript = function(src) return py.applescript(src) end },
  json = { encode = function(t) return py.encode(t) end, decode = function(s) return py.decode(s) end },
  http = {
    asyncPost = function(url, body, headers, cb) py.request("POST", url, body, cb) end,
    asyncGet = function(url, headers, cb) py.request("GET", url, nil, cb) end,
  },
  timer = {
    doAfter = function(s, fn) fn(); return timer(fn) end,
    doEvery = function(s, fn) local t = timer(fn); py.poll = t; return t end,
  },
  pasteboard = {
    getContents = function() return py.clipboard end,
    setContents = function(s) py.clipboard = s end,
  },
  eventtap = { keyStroke = function() py.paste() end },
  alert = { show = function(s) py.alert(s) end },
  sound = { getByName = function() return { play = function() py.sound() end } end },
  hotkey = { bind = function() end },
  menubar = { new = function()
    local m = {}
    function m:setTooltip() end
    function m:setTitle() end
    function m:setMenu(items) py.menu = items end
    function m:returnToMenuBar() py.icon = true end
    function m:removeFromMenuBar() py.icon = false end
    return m
  end },
}
"""


@unittest.skipIf(LuaRuntime is None, "lupa not installed")
class HammerspoonTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.app, self.session, self.open_sessions = ITERM, "AAA", {"AAA", "BBB"}
        self.clipboard, self.icon, self.menu, self.poll = "previous", False, None, None
        self.pasted, self.written, self.alerts, self.sounds, self.requests = [], [], [], 0, []
        self.lua.execute(FAKE_HS, self)
        self.module = self.lua.execute(MODULE.read_text(encoding="utf-8"))

    # --- fake Hammerspoon callbacks
    def applescript(self, src):
        if "current session of current window" in src:
            return True, self.session
        session = re.search(r'if id of s is "(.*?)"', src).group(1)
        if session not in self.open_sessions:
            return True, False
        for line in re.findall(r"write text \((.*)\) newline no", src):
            literal = max(re.findall(r'"((?:[^"\\]|\\.)*)"', line), key=len)
            self.written.append((session, re.sub(r"\\(.)", r"\1", literal), "[200~" in line))
        return True, True

    def encode(self, table):
        to_py = lambda v: {k: to_py(x) for k, x in v.items()} if hasattr(v, "items") else v
        return json.dumps(to_py(table))

    def decode(self, text):
        return self.lua.table_from(json.loads(text), recursive=True)

    def request(self, method, url, body, callback):
        self.requests.append((method, url.rsplit("/", 1)[1], json.loads(body) if body else None, callback))

    def paste(self):
        self.pasted.append(self.clipboard)

    def alert(self, text):
        self.alerts.append(text)

    def sound(self):
        self.sounds += 1

    # --- helpers
    def press(self, **response):
        self.module.toggle()
        method, path, body, callback = self.requests[-1]
        self.assertEqual((method, path), ("POST", "toggle"))
        callback(200, json.dumps(response))
        return body

    def tick(self, **status):
        self.poll.fn()
        self.requests[-1][3](200, json.dumps(status))

    def dictate(self, text, target):
        self.press(state="recording", result_id=0)
        self.press(state="done", result_id=1, text=text, target=target)

    # --- tests
    def test_hotkey_sends_the_focused_session(self):
        body = self.press(state="recording", result_id=0)
        self.assertEqual(body["target"], {"app": ITERM, "session": "AAA"})

    def test_text_goes_to_the_original_session_after_switching(self):
        self.press(state="recording", result_id=0)
        self.session = "BBB"
        self.press(state="done", result_id=1, text='say "hi" \\ 100%', target={"app": ITERM, "session": "AAA"})
        self.assertEqual(self.written, [("AAA", 'say "hi" \\ 100%', False)])
        self.assertEqual((self.pasted, self.clipboard), ([], "previous"))

    def test_long_text_is_written_in_separate_pastes(self):
        for text in (("perché città " * 200).strip(), "漢字" * 900):
            self.written.clear()
            self.dictate(text, {"app": ITERM, "session": "AAA"})
            self.assertEqual("".join(part for _, part, _ in self.written), text)
            self.assertTrue(all(len(p.encode()) <= 500 and bracketed for _, p, bracketed in self.written))

    def test_closed_session_leaves_the_text_in_the_clipboard(self):
        self.open_sessions = {"BBB"}
        self.dictate("hello", {"app": ITERM, "session": "AAA"})
        self.assertEqual((self.written, self.pasted, self.clipboard), ([], [], "hello"))
        self.assertEqual(len(self.alerts), 1)

    def test_other_apps_paste_and_restore_the_clipboard(self):
        self.app = "com.apple.TextEdit"
        text = ("word " * 300).strip()
        self.dictate(text, {"app": self.app})
        self.assertEqual("".join(self.pasted), text)
        self.assertGreater(len(self.pasted), 1)
        self.assertEqual(self.clipboard, "previous")

    def test_automatic_stop_is_delivered_once_by_polling(self):
        target = {"app": ITERM, "session": "AAA"}
        self.press(state="recording", result_id=4)
        self.tick(state="recording", result_id=4, last_text="old", result_target=target)
        self.assertEqual(self.written, [])
        self.tick(state="idle", result_id=5, last_text="new", result_target=target)
        self.tick(state="idle", result_id=5, last_text="new", result_target=target)
        self.assertEqual(self.written, [("AAA", "new", False)])

    def test_daemon_not_running_is_reported(self):
        self.module.toggle()
        self.requests[-1][3](-1, "Could not connect to the server.")
        self.assertEqual((self.sounds, len(self.alerts)), (1, 1))
        self.press(state="recording", result_id=0)  # the hotkey still works afterwards
        self.assertTrue(self.icon)

    def test_cancel_uses_post_hides_the_icon_and_delivers_nothing(self):
        self.press(state="recording", result_id=4)
        self.assertTrue(self.icon)
        self.menu[1].fn()
        self.assertEqual(self.requests[-1][:2], ("POST", "cancel"))
        self.assertFalse(self.icon)
        self.tick(state="idle", result_id=4, last_text="old", result_target=None)
        self.assertEqual((self.written, self.pasted), ([], []))


if __name__ == "__main__":
    unittest.main()
