import importlib.util
import os
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gh = _load_module("gnome_hotkey", ROOT / "scripts" / "gnome_hotkey.py")


class ConfigTests(unittest.TestCase):
    def test_clean_transcription_single_line(self):
        from qwen_dictate.config import clean_transcription

        raw = "  Ciao,\n questo è   un test.\n\nRiga successiva  "
        self.assertEqual(clean_transcription(raw), "Ciao, questo è un test. Riga successiva")

    def test_clean_transcription_strips_markers(self):
        from qwen_dictate.config import clean_transcription

        self.assertEqual(clean_transcription("language English<asr_text>Hello world</asr_text>"), "language English Hello world")
        self.assertEqual(clean_transcription(""), "")

    def test_language_hint(self):
        with mock.patch.dict(os.environ, {"QWEN_DICTATE_LANGUAGE": "auto"}, clear=False):
            from qwen_dictate.config import Settings

            self.assertIsNone(Settings().language_hint)
        with mock.patch.dict(os.environ, {"QWEN_DICTATE_LANGUAGE": "it"}, clear=False):
            from qwen_dictate.config import Settings

            self.assertEqual(Settings().language_hint, "it")


class GnomeHotkeyTests(unittest.TestCase):
    def test_to_gtk_accelerator(self):
        self.assertEqual(gh.to_gtk_accelerator("ctrl+alt+space"), "<Primary><Alt>space")
        self.assertEqual(gh.to_gtk_accelerator("super+shift+V"), "<Super><Shift>v")
        self.assertEqual(gh.to_gtk_accelerator("F8"), "f8")
        self.assertEqual(gh.to_gtk_accelerator("<Primary><Alt>space"), "<Primary><Alt>space")


class StatuslineTests(unittest.TestCase):
    def test_idle_is_invisible(self):
        from qwen_dictate.statusline import format_statusline

        self.assertEqual(format_statusline({"state": "idle", "state_since": 1000}, now=1010), "")

    def test_recording_shows_only_dot_and_timer(self):
        from qwen_dictate.statusline import format_statusline

        out = format_statusline({"state": "recording", "state_since": 1000}, now=1075)
        self.assertIn("01:15", out)
        self.assertIn("●", out)
        self.assertNotIn("Registrazione", out)
        self.assertNotIn("REC", out)

    def test_transcribing_shows_only_spinner(self):
        from qwen_dictate.statusline import format_statusline, SPINNER_FRAMES

        out = format_statusline({"state": "transcribing", "state_since": 1000}, now=1002)
        self.assertTrue(any(ch in out for ch in SPINNER_FRAMES))
        self.assertNotIn("Trascrizione", out)

    def test_recording_and_transcribing_badges_have_same_width(self):
        import re
        from qwen_dictate.statusline import format_statusline

        strip_ansi = lambda s: re.sub(r"\x1b\[[0-9;]*m", "", s)
        rec = strip_ansi(format_statusline({"state": "recording", "state_since": 1000}, now=1060))
        tra = strip_ansi(format_statusline({"state": "transcribing", "state_since": 1000}, now=1060))
        self.assertEqual(len(rec), 9)
        self.assertEqual(len(tra), 9)

    def test_pretty_hotkey(self):
        from qwen_dictate.config import pretty_hotkey

        self.assertEqual(pretty_hotkey("ctrl+alt+space"), "Ctrl+Alt+Space")
        self.assertEqual(pretty_hotkey("super+f8"), "Super+F8")


if __name__ == "__main__":
    unittest.main()
