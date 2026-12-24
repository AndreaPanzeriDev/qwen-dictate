"""Releasing the model memory when it is not needed."""
import time
import unittest
from unittest import mock

from qwen_dictate import engine, server
from qwen_dictate.config import default_toml_text, load_settings


class UnloadTests(unittest.TestCase):
    def setUp(self):
        for target, name in ((server, "play_cue"), (server, "notify"), (engine, "_release_cached_memory")):
            patcher = mock.patch.object(target, name)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)
        self.service = server.DictationService(load_settings())
        self.service.recorder = mock.Mock(stuck=False)
        self.transcriber = self.service.transcriber
        self.transcriber.model, self.transcriber.processor = object(), object()

    def unused_for(self, minutes, limit=10.0):
        self.service.state_since = self.transcriber.last_used = time.time() - minutes * 60
        settings = load_settings()
        settings.values["unload_after_minutes"] = limit
        with mock.patch.object(server, "load_settings", return_value=settings):
            self.service.unload_if_unused()
        return self.transcriber.unloaded

    def test_unloads_only_after_the_configured_time(self):
        self.assertFalse(self.unused_for(9))
        self.assertTrue(self.transcriber.is_loaded)
        self.assertTrue(self.unused_for(11))
        self.assertFalse(self.transcriber.is_loaded)
        self.assertTrue(self.service.status()["model_unloaded"])

    def test_zero_keeps_the_model_loaded(self):
        self.assertFalse(self.unused_for(600, limit=0))

    def test_never_unloads_while_recording(self):
        self.service.state = "recording"
        self.assertFalse(self.unused_for(60))

    def test_recording_starts_at_once_and_the_model_is_reloaded_at_the_end(self):
        self.unused_for(11)
        self.service.recorder.stop.return_value = ([0.0] * 16000, 1.0)
        with mock.patch.object(self.transcriber, "load") as load:
            load.side_effect = lambda: vars(self.transcriber).update(model=object(), processor=object())
            self.assertEqual(self.service.toggle(inject=False)["state"], "recording")
            load.assert_not_called()
            with mock.patch.object(self.transcriber, "_transcribe_file", return_value={"text": "hello"}):
                self.assertEqual(self.service.toggle(inject=False)["text"], "hello")
            load.assert_called_once()

    def test_first_load_still_asks_to_wait(self):
        self.transcriber.model = None
        self.assertEqual(self.service.toggle(inject=False)["state"], "loading")

    def test_memory_is_released_after_every_transcription_even_on_error(self):
        with mock.patch.object(self.transcriber, "_transcribe_file", side_effect=[{"text": "a"}, ValueError]):
            self.transcriber.transcribe_file("a.wav")
            self.assertEqual(self._release_cached_memory.call_count, 1)
            with self.assertRaises(ValueError):
                self.transcriber.transcribe_file("b.wav")
        self.assertEqual(self._release_cached_memory.call_count, 2)

    def test_setting_is_written_to_the_default_config(self):
        self.assertIn("unload_after_minutes = 10 ", default_toml_text())


if __name__ == "__main__":
    unittest.main()
