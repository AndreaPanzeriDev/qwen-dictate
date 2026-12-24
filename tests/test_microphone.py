"""A microphone that never closes must not lose the dictation or block the next ones."""
import threading
import unittest
from unittest import mock

import numpy as np

from qwen_dictate import audio, server
from qwen_dictate.config import load_settings


class StuckMicrophoneTests(unittest.TestCase):
    def setUp(self):
        self.release = threading.Event()
        self.addCleanup(self.release.set)
        for target, name, new in (
            (server, "play_cue", mock.Mock()), (server, "notify", mock.Mock()),
            (server.os, "_exit", mock.Mock()), (audio, "CLOSE_TIMEOUT", 0.05),
        ):
            patcher = mock.patch.object(target, name, new)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.stream = mock.Mock()
        patcher = mock.patch.object(audio.sd, "InputStream", side_effect=self.open_stream)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.service = server.DictationService(load_settings())
        self.service.transcriber = mock.Mock(is_loaded=True, unloaded=False, load_error=None, device="cpu")
        self.service.transcriber.transcribe_array.return_value = {"text": "hello", "language": "English"}

    def open_stream(self, callback, **kwargs):
        for _ in range(10):
            callback(np.full((1024, 1), 0.5, dtype=np.float32), 1024, None, None)
        return self.stream

    def record(self, finish):
        self.assertEqual(self.service.toggle(inject=False)["state"], "recording")
        self.service.recorder._started_at -= 5
        with mock.patch.object(server.threading, "Timer") as timer:
            result = finish()
        return result, timer

    def test_text_is_delivered_and_the_daemon_restarts(self):
        self.stream.stop.side_effect = self.release.wait
        result, timer = self.record(lambda: self.service.toggle(inject=False))
        self.assertEqual((result["state"], result["text"]), ("done", "hello"))
        self.assertEqual(self.service.transcriber.transcribe_array.call_args[0][0].size, 10 * 1024)
        timer.assert_called_once_with(3.0, server.os._exit, args=(1,))
        self.assertEqual(self.service.toggle(inject=False)["state"], "loading")

    def test_cancel_also_restarts(self):
        self.stream.stop.side_effect = self.release.wait
        _, timer = self.record(self.service.cancel)
        timer.assert_called_once()

    def test_normal_close_does_not_restart(self):
        result, timer = self.record(lambda: self.service.toggle(inject=False))
        self.assertEqual(result["state"], "done")
        self.stream.close.assert_called_once()
        timer.assert_not_called()


if __name__ == "__main__":
    unittest.main()
