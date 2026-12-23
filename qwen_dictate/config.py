from __future__ import annotations

import os
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .ui_presets import DEFAULT_UI

APP_NAME = "qwen-dictate"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
SAMPLE_RATE = 16000
DEFAULT_MODEL = "Qwen/Qwen3-ASR-1.7B-hf"
DEFAULT_PROMPT = (
    "Vocabulary: OpenCode, Claude Code, GitHub, Python, TypeScript, JavaScript, "
    "Docker, Kubernetes, Linux, macOS, git."
)


def config_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / APP_NAME
    return Path.home() / ".config" / APP_NAME


def config_file() -> Path:
    """Legacy shell-style KEY=VALUE config path (still supported)."""
    return config_dir() / "config.env"


def config_toml_file() -> Path:
    """Main user-friendly settings file (TOML)."""
    return config_dir() / "config.toml"


def data_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / APP_NAME
    return Path.home() / ".local" / "share" / APP_NAME


def read_env_file(path: Path | None = None) -> dict[str, str]:
    path = path or config_file()
    out: dict[str, str] = {}
    if not path.exists():
        return out
    try:
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[len("export ") :].strip()
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            if key:
                out[key] = value
    except OSError:
        pass
    return out


def read_toml_file(path: Path | None = None) -> dict[str, Any]:
    path = path or config_toml_file()
    if not path.exists():
        return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def clean_transcription(text: str) -> str:
    """Collapse newlines/extra spaces so TUIs (OpenCode/Claude Code) don't treat it as multiline paste."""
    if not text:
        return ""
    text = text.replace("<asr_text>", " ").replace("</asr_text>", " ")
    lines = [seg.strip() for seg in text.splitlines() if seg.strip()]
    joined = " ".join(lines)
    return " ".join(joined.split()).strip()


def _to_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in ("1", "true", "yes", "on")


# (field_name, toml_section, toml_key, env_key, cast_fn, default)
_FIELD_SPECS = [
    ("model_id", None, "model", "QWEN_DICTATE_MODEL", str, DEFAULT_MODEL),
    ("device", None, "device", "QWEN_DICTATE_DEVICE", str, "auto"),
    ("language", None, "language", "QWEN_DICTATE_LANGUAGE", str, "auto"),
    ("prompt", None, "prompt", "QWEN_DICTATE_PROMPT", str, DEFAULT_PROMPT),
    ("max_new_tokens", None, "max_new_tokens", "QWEN_DICTATE_MAX_NEW_TOKENS", int, 512),
    ("max_seconds", None, "max_seconds", "QWEN_DICTATE_MAX_SECONDS", int, 300),
    ("min_seconds", None, "min_seconds", "QWEN_DICTATE_MIN_SECONDS", float, 0.3),
    ("input_device", None, "input_device", "QWEN_DICTATE_INPUT_DEVICE", str, ""),
    ("host", None, "host", "QWEN_DICTATE_HOST", str, DEFAULT_HOST),
    ("port", None, "port", "QWEN_DICTATE_PORT", int, DEFAULT_PORT),
    ("hotkey", None, "hotkey", "QWEN_DICTATE_HOTKEY", str, "ctrl+alt+space"),
    (
        "paste_keys",
        None,
        "paste_keys",
        "QWEN_DICTATE_PASTE_KEYS",
        str,
        "cmd+v" if sys.platform == "darwin" else "ctrl+shift+v",
    ),
    ("auto_enter", None, "auto_enter", "QWEN_DICTATE_AUTO_ENTER", _to_bool, False),
    ("notifications", None, "notifications", "QWEN_DICTATE_NOTIFICATIONS", _to_bool, True),
    # Badge appearance
    ("recording_bg", "badge", "recording_bg", "QWEN_DICTATE_RECORDING_BG", str, DEFAULT_UI["recording_bg"]),
    ("recording_fg", "badge", "recording_fg", "QWEN_DICTATE_RECORDING_FG", str, DEFAULT_UI["recording_fg"]),
    ("transcribing_bg", "badge", "transcribing_bg", "QWEN_DICTATE_TRANSCRIBING_BG", str, DEFAULT_UI["transcribing_bg"]),
    ("transcribing_fg", "badge", "transcribing_fg", "QWEN_DICTATE_TRANSCRIBING_FG", str, DEFAULT_UI["transcribing_fg"]),
    ("transcribing_style", "badge", "transcribing_style", "QWEN_DICTATE_TRANSCRIBING_STYLE", str, DEFAULT_UI["transcribing_style"]),
    # Sound behaviour
    ("sounds_enabled", "sounds", "enabled", "QWEN_DICTATE_SOUNDS", _to_bool, True),
    ("sound_on_start", "sounds", "on_start", None, _to_bool, True),
    ("sound_on_finish", "sounds", "on_finish", None, _to_bool, True),
    ("sound_on_error", "sounds", "on_error", None, _to_bool, True),
    ("sound_tone_preset", "sounds", "tone_preset", None, str, "default"),
    ("sound_start_file", "sounds", "start_file", None, str, ""),
    ("sound_finish_file", "sounds", "finish_file", None, str, ""),
    ("sound_error_file", "sounds", "error_file", None, str, ""),
]


@dataclass
class Settings:
    values: dict[str, Any]

    @property
    def language_hint(self) -> str | None:
        lang = str(self.values.get("language", "auto")).strip()
        if not lang or lang.lower() in ("auto", "none", "null"):
            return None
        return lang

    @property
    def input_device_arg(self) -> int | str | None:
        dev = str(self.values.get("input_device", "")).strip()
        if not dev:
            return None
        if dev.lstrip("-").isdigit():
            return int(dev)
        return dev

    @property
    def base_url(self) -> str:
        return f"http://{self.values['host']}:{self.values['port']}"

    @property
    def spinner_frames(self) -> list[str]:
        from .ui_presets import get_style_frames

        return get_style_frames(str(self.values.get("transcribing_style", "wave")))

    def ui_dict(self) -> dict[str, Any]:
        v = self.values
        return {
            "recording_bg": v["recording_bg"],
            "recording_fg": v["recording_fg"],
            "transcribing_bg": v["transcribing_bg"],
            "transcribing_fg": v["transcribing_fg"],
            "transcribing_style": v["transcribing_style"],
            "transcribing_frames": self.spinner_frames,
        }

    def __getattr__(self, name: str) -> Any:
        # Backwards-compatible attribute access (settings.model_id, settings.sounds, etc.)
        vals = object.__getattribute__(self, "values")
        if name == "sounds":
            return bool(vals.get("sounds_enabled", True))
        if name in vals:
            return vals[name]
        raise AttributeError(name)


def load_settings() -> Settings:
    """Load settings with priority: defaults < config.env < config.toml < process env vars."""
    env_file_vals = read_env_file()
    toml_vals = read_toml_file()
    values: dict[str, Any] = {}

    for field_name, section, tkey, env_key, cast_fn, default in _FIELD_SPECS:
        raw: Any = default
        # 1. Legacy config.env
        if env_key and env_key in env_file_vals:
            raw = env_file_vals[env_key]
        # 2. config.toml (top-level or section key)
        toml_source = toml_vals if section is None else toml_vals.get(section, {})
        if isinstance(toml_source, dict) and tkey in toml_source:
            raw = toml_source[tkey]
        # 3. Explicit process environment overrides
        if env_key and env_key in os.environ:
            raw = os.environ[env_key]
        try:
            values[field_name] = cast_fn(raw, default) if cast_fn is _to_bool else cast_fn(raw)
        except (ValueError, TypeError):
            values[field_name] = default

    values["device"] = str(values["device"]).strip().lower()
    return Settings(values)


def default_toml_text(settings: Settings | None = None) -> str:
    import json

    s = settings or load_settings()
    v = s.values
    q = lambda x: json.dumps(str(x), ensure_ascii=False)
    b = lambda x: "true" if x else "false"
    return f'''# qwen-dictate — Configurazione principale
# Le modifiche a [badge] e [sounds] si applicano DA SOLE entro ~1 secondo,
# senza riavviare daemon, OpenCode o Claude Code.

# Modello e riconoscimento (model/device richiedono restart del servizio)
model = {q(v["model_id"])}
device = {q(v["device"])}              # auto | cuda | mps | cpu
language = {q(v["language"])}          # auto | Italian | English | it | en ...
prompt = {q(v["prompt"])}              # vocabolario tecnico suggerito al modello
hotkey = {q(v["hotkey"])}              # combinazione mostrata nei messaggi

# Registrazione
input_device = {q(v["input_device"])}  # "" = microfono predefinito, o indice/nome da 'qwen-dictate devices'
max_seconds = {int(v["max_seconds"])}  # durata massima prima dello stop automatico

# Inserimento testo
paste_keys = {q(v["paste_keys"])}      # ctrl+shift+v su Linux, cmd+v su macOS
auto_enter = {b(v["auto_enter"])}      # true = premi Invio subito dopo aver incollato
notifications = {b(v["notifications"])} # notifiche desktop solo per avvisi/errori

[badge]
# Colori in formato esadecimale #RRGGBB (cambia sia OpenCode sia Claude Code entro 1s)
recording_bg = {q(v["recording_bg"])}
recording_fg = {q(v["recording_fg"])}
transcribing_bg = {q(v["transcribing_bg"])}
transcribing_fg = {q(v["transcribing_fg"])}
# Stile animazione trascrizione: "wave" (barre audio) | "dots" | "pulse" | "circle" | "braille"
transcribing_style = {q(v["transcribing_style"])}

[sounds]
# enabled = interruttore generale dei suoni
enabled = {b(v["sounds_enabled"])}
# Attiva/disattiva separatamente il suono all'inizio e alla fine del dettato
on_start = {b(v["sound_on_start"])}
on_finish = {b(v["sound_on_finish"])}
on_error = {b(v["sound_on_error"])}
# Tono integrato se non imposti un file: "default" | "chime" | "soft" | "pop"
tone_preset = {q(v["sound_tone_preset"])}
# Percorsi opzionali a file audio personalizzati (es. .wav, .aiff, .mp3, .ogg).
# Lascia "" per usare i toni integrati.
# Esempi: start_file = "/home/andrea/Suoni/inizio.wav"  oppure  "/Users/andrea/Sounds/start.aiff"
start_file = {q(v["sound_start_file"])}
finish_file = {q(v["sound_finish_file"])}
error_file = {q(v["sound_error_file"])}
'''


def write_default_config(path: Path | None = None, force: bool = False) -> bool:
    path = path or config_toml_file()
    if path.exists() and not force:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(default_toml_text(), encoding="utf-8")
    return True


def pretty_hotkey(combo: str) -> str:
    names = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "super": "Super", "cmd": "Cmd", "space": "Space"}
    parts = []
    for raw in combo.split("+"):
        p = raw.strip().lower()
        if not p:
            continue
        if p in names:
            parts.append(names[p])
        elif len(p) == 1 or re.fullmatch(r"f\d+", p):
            parts.append(p.upper())
        else:
            parts.append(p.capitalize())
    return "+".join(parts)
