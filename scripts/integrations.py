#!/usr/bin/env python3
"""Configure OpenCode (cli.json + TUI plugin) and Claude Code (statusLine) for qwen-dictate.

Preserves all unrelated user settings and stores original values so uninstall.sh
can restore them cleanly.
"""
from __future__ import annotations

import argparse
import json
import shlex
import shutil
import sys
from pathlib import Path


def read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        # Very small tolerance for JSONC single-line comments outside strings.
        lines = []
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.lstrip()
            if stripped.startswith("//"):
                continue
            lines.append(line)
        return json.loads("\n".join(lines))


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def script_shows_indicator(command: str) -> bool:
    """True if a custom statusLine script already runs qwen-dictate itself."""
    try:
        tokens = shlex.split(command)
    except ValueError:
        return False
    for token in tokens:
        try:
            path = Path(token).expanduser()
            if path.name != "qwen-dictate" and path.is_file():
                if "qwen-dictate" in path.read_text(encoding="utf-8", errors="ignore"):
                    return True
        except (OSError, RuntimeError, ValueError):
            continue
    return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["install", "uninstall"])
    parser.add_argument("--repo-dir", required=True)
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--bin-dir", required=True)
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    backup_file = data_dir / "integrations-backup.json"
    opencode_cfg = Path.home() / ".config" / "opencode"
    cli_json = opencode_cfg / "cli.json"
    plugin_target_dir = opencode_cfg / "plugins" / "qwen-dictate"
    claude_settings = Path.home() / ".claude" / "settings.json"
    statusline_cmd = f"{args.bin_dir}/qwen-dictate statusline"

    if args.action == "install":
        data_dir.mkdir(parents=True, exist_ok=True)
        cli_data = read_json(cli_json)
        claude_data = read_json(claude_settings)

        if not backup_file.exists():
            backup = {
                "opencode_prompt_existed": isinstance(cli_data.get("prompt"), dict),
                "opencode_prev_paste": (cli_data.get("prompt") or {}).get("paste"),
                "claude_prev_statusline": claude_data.get("statusLine"),
            }
            write_json(backup_file, backup)

        # 1. OpenCode: never collapse pastes into [Pasted ~N lines]
        prompt_cfg = dict(cli_data.get("prompt") or {})
        prompt_cfg["paste"] = "full"
        cli_data.setdefault("$schema", "https://opencode.ai/v2/cli.json")
        cli_data["prompt"] = prompt_cfg
        write_json(cli_json, cli_data)

        # Copy the TUI plugin into OpenCode's global plugins/ directory (plural).
        src_dir = Path(args.repo_dir) / "integrations" / "opencode"
        if plugin_target_dir.exists():
            shutil.rmtree(plugin_target_dir)
        shutil.copytree(src_dir, plugin_target_dir)
        print(f"OpenCode: prompt.paste='full' and TUI plugin installed in {plugin_target_dir}")

        # 2. Claude Code: native statusLine next to the prompt input
        # (keep a custom script that already includes the indicator)
        current_cmd = str((claude_data.get("statusLine") or {}).get("command", ""))
        if script_shows_indicator(current_cmd):
            print(f"Claude Code: kept the existing statusLine, it already shows the indicator ({current_cmd})")
        else:
            claude_data["statusLine"] = {
                "type": "command",
                "command": statusline_cmd,
                "refreshInterval": 1,
            }
            write_json(claude_settings, claude_data)
            print(f"Claude Code: statusLine configured in {claude_settings}")
        return 0

    # Uninstall: restore original values without touching unrelated settings.
    backup = read_json(backup_file) if backup_file.exists() else {}
    cli_data = read_json(cli_json)
    prompt_cfg = dict(cli_data.get("prompt") or {})
    if prompt_cfg.get("paste") == "full":
        if backup.get("opencode_prompt_existed", True) or backup.get("opencode_prev_paste") is not None:
            if backup.get("opencode_prev_paste") is None:
                prompt_cfg.pop("paste", None)
            else:
                prompt_cfg["paste"] = backup["opencode_prev_paste"]
        else:
            prompt_cfg.pop("paste", None)
        if not prompt_cfg and not backup.get("opencode_prompt_existed", True):
            cli_data.pop("prompt", None)
        else:
            cli_data["prompt"] = prompt_cfg
        write_json(cli_json, cli_data)

    if plugin_target_dir.exists():
        shutil.rmtree(plugin_target_dir)

    claude_data = read_json(claude_settings)
    if "qwen-dictate" in str((claude_data.get("statusLine") or {}).get("command", "")):
        if backup.get("claude_prev_statusline") is not None:
            claude_data["statusLine"] = backup["claude_prev_statusline"]
        else:
            claude_data.pop("statusLine", None)
        write_json(claude_settings, claude_data)
    print("OpenCode/Claude Code integrations removed and original values restored.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
