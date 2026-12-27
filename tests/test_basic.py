import importlib.util
import re
import tempfile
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
integrations = _load_module("integrations", ROOT / "scripts" / "integrations.py")


def clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    base = {k: v for k, v in __import__("os").environ.items() if not k.startswith("QWEN_DICTATE_")}
    if extra:
        base.update(extra)
    return base


class ConfigTests(unittest.TestCase):
    def test_clean_transcription_single_line(self):
        from qwen_dictate.config import clean_transcription

        self.assertEqual(
            clean_transcription("  Hello,\n this is   a café test.\n\nNext line  "),
            "Hello, this is a café test. Next line",
        )

    def test_pretty_hotkey(self):
        from qwen_dictate.config import pretty_hotkey

        self.assertEqual(pretty_hotkey("ctrl+alt+space"), "Ctrl+Alt+Space")
        self.assertEqual(pretty_hotkey("super+f8"), "Super+F8")

    def test_language_hint_with_toml_and_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_dir = Path(tmp) / "qwen-dictate"
            cfg_dir.mkdir()
            (cfg_dir / "config.toml").write_text('language = "it"\n', encoding="utf-8")
            with mock.patch.dict("os.environ", clean_env({"XDG_CONFIG_HOME": tmp}), clear=True):
                from qwen_dictate.config import load_settings

                self.assertEqual(load_settings().language_hint, "it")
            with mock.patch.dict("os.environ", clean_env({"XDG_CONFIG_HOME": tmp, "QWEN_DICTATE_LANGUAGE": "en"}), clear=True):
                from qwen_dictate.config import load_settings

                self.assertEqual(load_settings().language_hint, "en")


class BadgeAndSettingsTomlTests(unittest.TestCase):
    def test_custom_toml_badge_colors_icon_and_width(self):
        from qwen_dictate.config import load_settings
        from qwen_dictate.statusline import format_statusline

        for icon in ("◌", "○", "..."):
            with tempfile.TemporaryDirectory() as tmp:
                cfg_dir = Path(tmp) / "qwen-dictate"
                cfg_dir.mkdir()
                (cfg_dir / "config.toml").write_text(
                    f'[badge]\nrecording_bg = "#112233"\ntranscribing_bg = "#445566"\ntranscribing_icon = "{icon}"\n'
                    '[sounds]\nenabled = false\non_start = false\non_finish = true\n',
                    encoding="utf-8",
                )
                with mock.patch.dict("os.environ", clean_env({"XDG_CONFIG_HOME": tmp}), clear=True):
                    s = load_settings()
                    self.assertEqual(s.recording_bg, "#112233")
                    self.assertEqual(s.transcribing_bg, "#445566")
                    self.assertEqual(s.transcribing_icon, icon)
                    self.assertFalse(s.sounds_enabled)
                    self.assertFalse(s.sound_on_start)
                    self.assertTrue(s.sound_on_finish)

                    rec = format_statusline({"state": "recording", "state_since": 1000}, now=1065, settings=s)
                    tra1 = format_statusline({"state": "transcribing", "state_since": 1000}, now=1065, settings=s)
                    tra2 = format_statusline({"state": "transcribing", "state_since": 1000}, now=1066, settings=s)
                    self.assertIn("\x1b[48;2;17;34;51m", rec)
                    self.assertIn("\x1b[48;2;68;85;102m", tra1)
                    self.assertEqual(tra1, tra2, "A custom symbol must stay static")

                    strip_ansi = lambda x: re.sub(r"\x1b\[[0-9;]*m", "", x)
                    self.assertEqual(len(strip_ansi(rec)), len(strip_ansi(tra1)))
                    self.assertIn(icon, strip_ansi(tra1))

    def test_default_dots_move_one_step_per_second(self):
        from qwen_dictate.config import Settings
        from qwen_dictate.statusline import format_statusline
        from qwen_dictate.ui_presets import DEFAULT_UI

        badge = lambda state, now: re.sub(
            r"\x1b\[[0-9;]*m", "", format_statusline({"state": state, "state_since": 1000}, now, Settings(DEFAULT_UI))
        )
        steps = [badge("transcribing", 1000.5 + s) for s in range(4)]
        self.assertEqual([s.strip() for s in steps], ["• . .", ". • .", ". . •", "• . ."])
        self.assertEqual({len(s) for s in steps}, {len(badge("recording", 1000.5))})

    def test_default_toml_roundtrip(self):
        from qwen_dictate.config import default_toml_text, load_settings

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict("os.environ", clean_env({"XDG_CONFIG_HOME": tmp}), clear=True):
                (Path(tmp) / "qwen-dictate").mkdir()
                text = default_toml_text()
                (Path(tmp) / "qwen-dictate" / "config.toml").write_text(text, encoding="utf-8")
                s = load_settings()
                self.assertEqual(s.model_id, "Qwen/Qwen3-ASR-1.7B-hf")
                self.assertEqual(s.transcribing_icon, "•••")


class SoundTests(unittest.TestCase):
    def _settings(self, toml_extra: str = "") -> object:
        from qwen_dictate.config import Settings

        base = {
            "sounds_enabled": True,
            "sound_on_start": True,
            "sound_on_finish": True,
            "sound_on_error": True,
            "sound_tone_preset": "default",
            "sound_start_file": "",
            "sound_finish_file": "",
            "sound_error_file": "",
        }
        vals = dict(base)
        if "sounds_enabled=False" in toml_extra:
            vals["sounds_enabled"] = False
        return Settings(vals)

    def test_per_event_sound_toggles(self):
        from qwen_dictate.notify import play_cue
        from qwen_dictate.config import load_settings
        import os

        with tempfile.TemporaryDirectory() as tmp:
            cfg_dir = Path(tmp) / "qwen-dictate"
            cfg_dir.mkdir()
            (cfg_dir / "config.toml").write_text(
                '[sounds]\nenabled = true\non_start = false\non_finish = true\n',
                encoding="utf-8",
            )
            with mock.patch.dict("os.environ", clean_env({"XDG_CONFIG_HOME": tmp}), clear=True):
                s = load_settings()
                with mock.patch("qwen_dictate.notify._play_file", return_value=True) as m:
                    play_cue("start", s)
                    self.assertEqual(m.call_count, 0, "start sound must be silent when on_start=false")
                    play_cue("finish", s)
                    self.assertEqual(m.call_count, 1, "finish sound must play when on_finish=true")

    def test_custom_sound_file_used(self):
        from qwen_dictate.notify import play_cue
        from qwen_dictate.config import load_settings

        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "custom-start.wav"
            custom.write_bytes(b"RIFFfake")
            cfg_dir = Path(tmp) / "qwen-dictate"
            cfg_dir.mkdir()
            (cfg_dir / "config.toml").write_text(
                f'[sounds]\nstart_file = "{custom}"\n', encoding="utf-8"
            )
            with mock.patch.dict("os.environ", clean_env({"XDG_CONFIG_HOME": tmp}), clear=True):
                s = load_settings()
                with mock.patch("qwen_dictate.notify._play_file", return_value=True) as m:
                    play_cue("start", s)
                    self.assertEqual(m.call_args[0][0], custom)


class GnomeHotkeyTests(unittest.TestCase):
    def test_to_gtk_accelerator(self):
        self.assertEqual(gh.to_gtk_accelerator("ctrl+alt+space"), "<Primary><Alt>space")
        self.assertEqual(gh.to_gtk_accelerator("super+shift+V"), "<Super><Shift>v")
        self.assertEqual(gh.to_gtk_accelerator("F8"), "f8")


class ClaudeStatusLineTests(unittest.TestCase):
    def _install(self, script_body: str) -> tuple[dict, dict]:
        """Run the installer in a temporary HOME; return (statusLine before, after)."""
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            settings = home / ".claude" / "settings.json"
            before = {"type": "command", "command": "~/.claude/statusline.sh", "refreshInterval": 5}
            integrations.write_json(settings, {"statusLine": before})
            (home / ".claude" / "statusline.sh").write_text(script_body, encoding="utf-8")
            argv = ["integrations.py", "install", "--repo-dir", str(ROOT),
                    "--data-dir", str(home / "data"), "--bin-dir", str(home / "bin")]
            with mock.patch.dict("os.environ", clean_env({"HOME": tmp}), clear=True), \
                    mock.patch("sys.argv", argv), mock.patch("builtins.print"):
                self.assertEqual(integrations.main(), 0)
            return before, integrations.read_json(settings)["statusLine"]

    def test_install_keeps_script_that_already_shows_indicator(self):
        before, after = self._install('#!/bin/bash\n"$HOME/.local/bin/qwen-dictate" statusline\n')
        self.assertEqual(after, before)

    def test_install_replaces_unrelated_script(self):
        _, after = self._install("#!/bin/bash\necho hello\n")
        self.assertTrue(after["command"].endswith("/qwen-dictate statusline"))
        self.assertEqual(after["refreshInterval"], 1)


if __name__ == "__main__":
    unittest.main()
