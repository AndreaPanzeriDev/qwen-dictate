from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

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
    return config_dir() / "config.env"


def data_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / APP_NAME
    return Path.home() / ".local" / "share" / APP_NAME


def load_env_file(path: Path | None = None) -> None:
    """Load KEY=VALUE lines from config.env without overriding explicit env vars."""
    path = path or config_file()
    if not path.exists():
        return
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
            if key and key not in os.environ:
                os.environ[key] = value
    except OSError:
        pass


def _bool_env(key: str, default: bool) -> bool:
    raw = os.environ.get(key)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def clean_transcription(text: str) -> str:
    """Collapse newlines/extra spaces so TUIs (OpenCode/Claude Code) don't treat it as multiline paste."""
    if not text:
        return ""
    text = text.replace("<asr_text>", " ").replace("</asr_text>", " ")
    lines = [seg.strip() for seg in text.splitlines() if seg.strip()]
    joined = " ".join(lines)
    return " ".join(joined.split()).strip()


@dataclass
class Settings:
    model_id: str = field(default_factory=lambda: os.environ.get("QWEN_DICTATE_MODEL", DEFAULT_MODEL))
    device: str = field(default_factory=lambda: os.environ.get("QWEN_DICTATE_DEVICE", "auto").strip().lower())
    language: str = field(default_factory=lambda: os.environ.get("QWEN_DICTATE_LANGUAGE", "auto").strip())
    prompt: str = field(default_factory=lambda: os.environ.get("QWEN_DICTATE_PROMPT", DEFAULT_PROMPT))
    max_new_tokens: int = field(default_factory=lambda: int(os.environ.get("QWEN_DICTATE_MAX_NEW_TOKENS", "512")))
    max_seconds: int = field(default_factory=lambda: int(os.environ.get("QWEN_DICTATE_MAX_SECONDS", "300")))
    min_seconds: float = field(default_factory=lambda: float(os.environ.get("QWEN_DICTATE_MIN_SECONDS", "0.3")))
    input_device: str = field(default_factory=lambda: os.environ.get("QWEN_DICTATE_INPUT_DEVICE", "").strip())
    host: str = field(default_factory=lambda: os.environ.get("QWEN_DICTATE_HOST", DEFAULT_HOST))
    port: int = field(default_factory=lambda: int(os.environ.get("QWEN_DICTATE_PORT", str(DEFAULT_PORT))))
    hotkey: str = field(default_factory=lambda: os.environ.get("QWEN_DICTATE_HOTKEY", "ctrl+alt+space"))
    paste_keys: str = field(
        default_factory=lambda: os.environ.get(
            "QWEN_DICTATE_PASTE_KEYS",
            "cmd+v" if sys.platform == "darwin" else "ctrl+shift+v",
        )
    )
    auto_enter: bool = field(default_factory=lambda: _bool_env("QWEN_DICTATE_AUTO_ENTER", False))
    sounds: bool = field(default_factory=lambda: _bool_env("QWEN_DICTATE_SOUNDS", True))
    notifications: bool = field(default_factory=lambda: _bool_env("QWEN_DICTATE_NOTIFICATIONS", True))

    @property
    def language_hint(self) -> str | None:
        lang = self.language.strip()
        if not lang or lang.lower() in ("auto", "none", "null"):
            return None
        return lang

    @property
    def input_device_arg(self) -> int | str | None:
        dev = self.input_device
        if not dev:
            return None
        if dev.lstrip("-").isdigit():
            return int(dev)
        return dev

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"


def pretty_hotkey(combo: str) -> str:
    import re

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


def load_settings() -> Settings:
    load_env_file()
    return Settings()
