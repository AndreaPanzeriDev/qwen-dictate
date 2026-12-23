#!/usr/bin/env python3
"""Register, update or remove the GNOME custom keyboard shortcut for qwen-dictate.

Works on both Wayland and X11 without extra daemons or Accessibility permissions.
"""
from __future__ import annotations

import argparse
import ast
import shutil
import subprocess
import sys

SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
CB_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"


def to_gtk_accelerator(binding: str) -> str:
    binding = binding.strip()
    if binding.startswith("<"):
        return binding
    parts = [p.strip().lower() for p in binding.split("+") if p.strip()]
    mods = []
    key = ""
    for part in parts:
        if part in ("ctrl", "control", "primary"):
            mods.append("Primary")
        elif part == "alt":
            mods.append("Alt")
        elif part == "shift":
            mods.append("Shift")
        elif part in ("super", "meta", "win", "cmd"):
            mods.append("Super")
        else:
            key = part
    return "".join(f"<{m}>" for m in mods) + key


def _get(args: list[str]) -> str:
    return subprocess.run(["gsettings", "get", *args], capture_output=True, text=True, check=True).stdout.strip()


def _set(schema_path: str, key: str, value: str) -> None:
    subprocess.run(["gsettings", "set", schema_path, key, value], check=True)


def list_custom_paths() -> list[str]:
    raw = _get([SCHEMA, "custom-keybindings"])
    if raw in ("", "@as []", "[]"):
        return []
    paths = ast.literal_eval(raw.replace("@as ", ""))
    return list(paths)


def write_custom_paths(paths: list[str]) -> None:
    formatted = "[" + ", ".join(f"'{p}'" for p in paths) + "]"
    if not paths:
        formatted = "@as []"
    subprocess.run(["gsettings", "set", SCHEMA, "custom-keybindings", formatted], check=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--binding", default="ctrl+alt+space", help="es. ctrl+alt+space o <Primary><Alt>space")
    parser.add_argument("--command", required=True, help="Comando completo da eseguire")
    parser.add_argument("--remove", action="store_true", help="Rimuovi la scorciatoia qwen-dictate")
    args = parser.parse_args()

    if not shutil.which("gsettings"):
        print("gsettings non trovato: imposta manualmente una scorciatoia per il comando qwen-dictate toggle", file=sys.stderr)
        return 1

    paths = list_custom_paths()
    target_path = None
    for p in paths:
        cmd = _get([f"{CB_SCHEMA}:{p}", "command"])
        if "qwen-dictate" in cmd:
            target_path = p
            break

    if args.remove:
        if target_path is not None:
            new_paths = [p for p in paths if p != target_path]
            write_custom_paths(new_paths)
            print(f"Scorciatoia GNOME rimossa ({target_path})")
        else:
            print("Nessuna scorciatoia qwen-dictate trovata")
        return 0

    if target_path is None:
        n = 0
        existing = set(paths)
        while f"/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/custom{n}/" in existing:
            n += 1
        target_path = f"/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/custom{n}/"
        paths.append(target_path)
        write_custom_paths(paths)

    schema_path = f"{CB_SCHEMA}:{target_path}"
    accel = to_gtk_accelerator(args.binding)
    _set(schema_path, "name", "'Qwen Dictate'")
    _set(schema_path, "binding", f"'{accel}'")
    _set(schema_path, "command", "'" + args.command.replace("'", "'\\''") + "'")
    print(f"Scorciatoia GNOME registrata: {accel} -> {args.command}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
