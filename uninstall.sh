#!/usr/bin/env bash
# Cleanly uninstall qwen-dictate service, hotkey and files (keeps Hugging Face cache unless --purge).
set -euo pipefail

PURGE=0
if [ "${1:-}" = "--purge" ]; then
  PURGE=1
fi

OS_NAME="$(uname -s)"
BIN_DIR="${HOME}/.local/bin"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/qwen-dictate"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd || true)"
if [ "$OS_NAME" = "Darwin" ]; then
  DATA_DIR="${HOME}/Library/Application Support/qwen-dictate"
else
  DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/qwen-dictate"
fi

if [ -n "${REPO_DIR}" ] && [ -f "${REPO_DIR}/scripts/integrations.py" ]; then
  python3 "${REPO_DIR}/scripts/integrations.py" uninstall --repo-dir "${REPO_DIR}" --data-dir "${DATA_DIR}" --bin-dir "${BIN_DIR}" || true
fi

if [ "$OS_NAME" = "Darwin" ]; then
  PLIST="${HOME}/Library/LaunchAgents/dev.andrea.qwen-dictate.plist"
  launchctl bootout "gui/$(id -u)/dev.andrea.qwen-dictate" 2>/dev/null || true
  rm -f "${PLIST}" "${HOME}/.hammerspoon/qwen-dictate-overlay.lua"
  rm -rf "${DATA_DIR}"
  if [ -f "${HOME}/.hammerspoon/init.lua" ]; then
    python3 - "${HOME}/.hammerspoon/init.lua" <<'PY'
import sys
from pathlib import Path
p = Path(sys.argv[1])
text = p.read_text(encoding="utf-8")
begin = "-- BEGIN qwen-dictate (managed by setup.sh)"
end = "-- END qwen-dictate"
if begin in text and end in text:
    s = text.index(begin)
    e = text.index(end) + len(end)
    text = text[:s].rstrip() + "\n" + text[e:].lstrip("\n")
    p.write_text(text, encoding="utf-8")
PY
  fi
  rm -f "${HOME}/.hammerspoon/qwen-dictate.lua"
  # Restart Hammerspoon (only if it is running) so the hotkey is really gone.
  if killall Hammerspoon 2>/dev/null; then
    sleep 1
    open -g -a Hammerspoon || true
  fi
else
  systemctl --user disable --now qwen-dictate.service 2>/dev/null || true
  rm -f "${HOME}/.config/systemd/user/qwen-dictate.service"
  systemctl --user daemon-reload 2>/dev/null || true
  REPO_SCRIPT="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd || true)/scripts/gnome_hotkey.py"
  if [ -f "${REPO_SCRIPT}" ]; then
    python3 "${REPO_SCRIPT}" --remove --command dummy || true
  fi
  rm -rf "${DATA_DIR}"
fi

rm -f "${BIN_DIR}/qwen-dictate"
if [ "${PURGE}" -eq 1 ]; then
  rm -rf "${CONFIG_DIR}"
  echo "Removed service, hotkey, application files and configuration."
else
  echo "Removed service, hotkey and application files (configuration kept in ${CONFIG_DIR})."
fi
