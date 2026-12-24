"""Where the indicator is shown and where/how the transcribed text is delivered."""
import unittest
from unittest import mock

ITERM = "com.googlecode.iterm2"
HERE = {"ITERM_SESSION_ID": "w0t0p2:AAA", "__CFBundleIdentifier": ITERM}


class DictationTargetTests(unittest.TestCase):
    def test_only_the_original_session_shows_the_indicator(self):
        from qwen_dictate.statusline import is_dictation_target

        self.assertTrue(is_dictation_target({"app": ITERM, "session": "AAA"}, HERE))
        self.assertFalse(is_dictation_target({"app": ITERM, "session": "BBB"}, HERE))
        self.assertFalse(is_dictation_target({"app": ITERM, "session": "AAA"}, {}))

    def test_other_apps_are_matched_by_bundle_id(self):
        from qwen_dictate.statusline import is_dictation_target

        self.assertFalse(is_dictation_target({"app": "com.tinyspeck.slackmacgap"}, HERE))
        self.assertTrue(is_dictation_target({"app": ITERM}, HERE))

    def test_unknown_origin_shows_everywhere(self):
        from qwen_dictate.statusline import is_dictation_target

        self.assertTrue(is_dictation_target(None, HERE))
        self.assertTrue(is_dictation_target({"app": ITERM}, {}))


class ServiceTargetTests(unittest.TestCase):
    def setUp(self):
        from qwen_dictate import server
        from qwen_dictate.config import load_settings

        self.service = server.DictationService(load_settings())
        self.service.recorder = mock.Mock(stuck=False)
        self.service.recorder.stop.return_value = ("audio", 5.0)
        self.service.transcriber = mock.Mock(is_loaded=True, load_error=None, device="cpu")
        self.service.transcriber.transcribe_array.return_value = {"text": "hello", "language": "English"}
        for name in ("play_cue", "notify"):  # no real sounds or notifications
            patcher = mock.patch.object(server, name)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_result_keeps_the_target_of_the_first_hotkey_press(self):
        first, second = {"app": ITERM, "session": "AAA"}, {"app": ITERM, "session": "BBB"}
        started = self.service.toggle(inject=False, target=first)
        self.assertEqual(self.service.status()["target"], first)

        done = self.service.toggle(inject=False, target=second)
        self.assertEqual(done["target"], first)
        self.assertGreater(done["result_id"], started["result_id"])

        status = self.service.status()
        self.assertIsNone(status["target"])
        self.assertEqual((status["result_id"], status["result_target"]), (done["result_id"], first))

    def test_automatic_stop_leaves_the_result_in_the_status(self):
        started = self.service.toggle(inject=False, target={"app": ITERM, "session": "AAA"})
        with mock.patch.object(self.service, "_inject_default", return_value=False):
            self.service._auto_stop()
        status = self.service.status()
        self.assertGreater(status["result_id"], started["result_id"])
        self.assertEqual(status["last_text"], "hello")

    def test_silence_does_not_produce_a_result(self):
        self.service.transcriber.transcribe_array.return_value = {"text": "", "language": None}
        started = self.service.toggle(inject=False)
        self.assertEqual(self.service.toggle(inject=False)["state"], "empty")
        self.assertEqual(self.service.status()["result_id"], started["result_id"])


class LongTextTests(unittest.TestCase):
    def test_split_text_keeps_every_character_below_the_limit(self):
        from qwen_dictate.inject import MAX_PART, split_text

        for text in ("short", "perché città " * 300, "x" * 1700, "漢字" * 900):
            parts = split_text(text)
            self.assertEqual("".join(parts), text)
            self.assertLessEqual(max(map(len, parts)), MAX_PART)

    def test_inject_text_pastes_every_part_in_order(self):
        from qwen_dictate import inject

        text = ("word " * 300).strip()
        clipboard = mock.Mock()
        clipboard.get.return_value = "previous"
        pasted = []
        paste = lambda keys: pasted.append(clipboard.set.call_args[0][0])
        with mock.patch.object(inject, "Clipboard", return_value=clipboard), \
                mock.patch.object(inject.time, "sleep"), \
                mock.patch.object(inject.threading, "Timer"), \
                mock.patch.object(inject, "_send_paste_keystroke_linux", paste), \
                mock.patch.object(inject, "_send_paste_keystroke_macos", paste):
            inject.inject_text(text, "ctrl+shift+v")
        self.assertGreater(len(pasted), 1)
        self.assertEqual("".join(pasted), text)

    def test_token_budget_grows_with_the_audio(self):
        from qwen_dictate.engine import token_budget

        self.assertEqual(token_budget(512, 10), 512)
        self.assertGreaterEqual(token_budget(512, 300), 300 * 8)


if __name__ == "__main__":
    unittest.main()
