#!/usr/bin/env bash
# qwen-dictate installer for macOS (Apple Silicon / Intel) and Ubuntu / Debian (Wayland & X11).
# Re-runnable and idempotent. Only uses sudo on Linux if required system libraries are missing.

set -euo pipefail

REPO_URL="https://github.com/AndreaPanzeriDev/qwen-dictate.git"
PYTHON_VERSION="3.12"
MODEL_ID="${QWEN_DICTATE_MODEL:-Qwen/Qwen3-ASR-1.7B-hf}"
HOTKEY="${QWEN_DICTATE_HOTKEY:-ctrl+alt+space}"
DO_DOWNLOAD=1

OS_NAME="$(uname -s)"
if [ "$OS_NAME" = "Darwin" ]; then
  DATA_DIR="${HOME}/Library/Application Support/qwen-dictate"
else
  DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/qwen-dictate"
fi
VENV_DIR="${DATA_DIR}/venv"
BIN_DIR="${HOME}/.local/bin"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/qwen-dictate"
CONFIG_FILE="${CONFIG_DIR}/config.env"

usage() {
  cat <<EOF
Usage: ./setup.sh [options]

Options:
  --model MODEL_ID     Hugging Face model (default: Qwen/Qwen3-ASR-1.7B-hf)
  --hotkey COMBO       Toggle shortcut (default: ctrl+alt+space)
  --no-download        Do not pre-download the model weights during setup
  -h, --help           Show this help

Examples:
  ./setup.sh
  ./setup.sh --model Qwen/Qwen3-ASR-0.6B-hf --hotkey f8
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --model) MODEL_ID="$2"; shift 2 ;;
    --hotkey) HOTKEY="$2"; shift 2 ;;
    --no-download) DO_DOWNLOAD=0; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage; exit 1 ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd || true)"

# Allow `curl -fsSL .../setup.sh | bash`: clone repo locally and re-run from it.
if [ -z "$SCRIPT_DIR" ] || [ ! -f "${SCRIPT_DIR}/pyproject.toml" ]; then
  echo "==> Cloning repository into ${DATA_DIR}/src..."
  mkdir -p "${DATA_DIR}"
  if [ -d "${DATA_DIR}/src/.git" ]; then
    git -C "${DATA_DIR}/src" pull --ff-only
  else
    git clone "${REPO_URL}" "${DATA_DIR}/src"
  fi
  exec bash "${DATA_DIR}/src/setup.sh" "$@" --model "${MODEL_ID}" --hotkey "${HOTKEY}"
fi

REPO_DIR="${SCRIPT_DIR}"
export PATH="${BIN_DIR}:/opt/homebrew/bin:/usr/local/bin:${PATH}"

echo "==> qwen-dictate setup (${OS_NAME})"

# 1. System packages / dependencies
has_shared_lib() {
  find /lib /usr/lib -maxdepth 4 -name "$1" -print -quit 2>/dev/null | grep -q .
}

install_linux_system_deps() {
  local missing_pkgs=()
  if ! has_shared_lib "libportaudio.so.2"; then
    missing_pkgs+=(libportaudio2)
  fi
  if ! has_shared_lib "libsndfile.so.1"; then
    missing_pkgs+=(libsndfile1)
  fi
  if ! command -v wl-copy >/dev/null 2>&1 && ! command -v xclip >/dev/null 2>&1; then
    missing_pkgs+=(wl-clipboard xclip)
  fi
  if ! command -v notify-send >/dev/null 2>&1; then
    missing_pkgs+=(libnotify-bin)
  fi
  if ! command -v git >/dev/null 2>&1; then
    missing_pkgs+=(git)
  fi

  if [ "${#missing_pkgs[@]}" -gt 0 ]; then
    if command -v apt-get >/dev/null 2>&1; then
      echo "==> Installing required system packages: ${missing_pkgs[*]}"
      sudo apt-get update
      sudo apt-get install -y "${missing_pkgs[@]}"
    else
      echo "WARNING: missing packages (${missing_pkgs[*]}). Install them with your package manager." >&2
    fi
  else
    echo "==> System libraries already present (no sudo needed)."
  fi
}

install_macos_system_deps() {
  if ! command -v brew >/dev/null 2>&1; then
    echo "ERROR: Homebrew not found. Install it from https://brew.sh and run setup.sh again." >&2
    exit 1
  fi
  if ! brew list portaudio >/dev/null 2>&1; then
    echo "==> Installing portaudio via Homebrew..."
    brew install portaudio
  fi
  if ! brew list --cask hammerspoon >/dev/null 2>&1 && [ ! -d "/Applications/Hammerspoon.app" ]; then
    echo "==> Installing Hammerspoon via Homebrew..."
    brew install --cask hammerspoon
  fi
}

if [ "$OS_NAME" = "Darwin" ]; then
  install_macos_system_deps
elif [ "$OS_NAME" = "Linux" ]; then
  install_linux_system_deps
else
  echo "Unsupported operating system: ${OS_NAME}" >&2
  exit 1
fi

# 2. Ensure uv
if ! command -v uv >/dev/null 2>&1; then
  echo "==> Installing uv (Python/venv manager, no sudo)..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="${HOME}/.local/bin:${PATH}"
fi

# 3. Python 3.12 virtualenv (isolated from system Python 3.14+)
echo "==> Preparing Python ${PYTHON_VERSION} environment in ${VENV_DIR}..."
uv python install "${PYTHON_VERSION}"
mkdir -p "${DATA_DIR}" "${CONFIG_DIR}" "${BIN_DIR}"
if [ ! -x "${VENV_DIR}/bin/python" ]; then
  uv venv --python "${PYTHON_VERSION}" "${VENV_DIR}"
fi

echo "==> Installing Python packages (torch, transformers, fastapi, sounddevice)..."
uv pip install --python "${VENV_DIR}/bin/python" -e "${REPO_DIR}"

# 4. Default config (preserves existing user config)
if [ ! -f "${CONFIG_FILE}" ]; then
  cat > "${CONFIG_FILE}" <<EOF
# qwen-dictate configuration
QWEN_DICTATE_MODEL="${MODEL_ID}"
QWEN_DICTATE_DEVICE="auto"
QWEN_DICTATE_HOTKEY="${HOTKEY}"
QWEN_DICTATE_LANGUAGE="auto"
QWEN_DICTATE_PROMPT="Vocabulary: OpenCode, Claude Code, GitHub, Python, TypeScript, JavaScript, Docker, Kubernetes, Linux, macOS, git."
QWEN_DICTATE_MAX_NEW_TOKENS="512"
QWEN_DICTATE_MAX_SECONDS="300"
# Leave empty to use the default microphone, or set an index/name from 'qwen-dictate devices'
QWEN_DICTATE_INPUT_DEVICE=""
# Paste keys can be overridden with QWEN_DICTATE_PASTE_KEYS: "ctrl+shift+v" (Linux default), "cmd+v" (macOS default)
QWEN_DICTATE_AUTO_ENTER="false"
QWEN_DICTATE_SOUNDS="true"
QWEN_DICTATE_NOTIFICATIONS="true"
EOF
else
  if ! grep -q "QWEN_DICTATE_MODEL=" "${CONFIG_FILE}"; then
    echo "QWEN_DICTATE_MODEL=\"${MODEL_ID}\"" >> "${CONFIG_FILE}"
  fi
  if ! grep -q "QWEN_DICTATE_HOTKEY=" "${CONFIG_FILE}"; then
    echo "QWEN_DICTATE_HOTKEY=\"${HOTKEY}\"" >> "${CONFIG_FILE}"
  fi
fi

# Main human-friendly TOML settings file (preserves existing customizations; imports legacy config.env values)
"${VENV_DIR}/bin/python" -c "from qwen_dictate.config import write_default_config; write_default_config()"

# 5. Wrapper executable in ~/.local/bin/qwen-dictate
cat > "${BIN_DIR}/qwen-dictate" <<EOF
#!/usr/bin/env bash
export PATH="\$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:\$PATH"
exec "${VENV_DIR}/bin/python" -m qwen_dictate.cli "\$@"
EOF
chmod +x "${BIN_DIR}/qwen-dictate"

# 6. Pre-download model weights
if [ "${DO_DOWNLOAD}" -eq 1 ]; then
  echo "==> Downloading/verifying ${MODEL_ID} model weights from Hugging Face..."
  "${VENV_DIR}/bin/python" -c "from huggingface_hub import snapshot_download; snapshot_download('${MODEL_ID}')"
fi

# 7. OpenCode & Claude Code native integrations (prompt.paste=full, TUI indicator, statusLine)
python3 "${REPO_DIR}/scripts/integrations.py" install --repo-dir "${REPO_DIR}" --data-dir "${DATA_DIR}" --bin-dir "${BIN_DIR}"

# 8. Background service + global hotkey per OS
setup_linux() {
  local unit_dir="${HOME}/.config/systemd/user"
  mkdir -p "${unit_dir}"
  cat > "${unit_dir}/qwen-dictate.service" <<EOF
[Unit]
Description=Qwen3-ASR local dictation daemon
After=network.target sound.target

[Service]
Type=simple
ExecStart=${VENV_DIR}/bin/python -m qwen_dictate.server
Restart=on-failure
RestartSec=3
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=default.target
EOF

  # Ensure systemd user manager knows graphical session env (Wayland, DBus, etc.)
  if [ -n "${XDG_RUNTIME_DIR:-}" ] || [ "$(ps -p 1 -o comm= 2>/dev/null || true)" = "systemd" ]; then
    systemctl --user import-environment DISPLAY WAYLAND_DISPLAY XDG_RUNTIME_DIR DBUS_SESSION_BUS_ADDRESS XDG_CURRENT_DESKTOP 2>/dev/null || true
    systemctl --user daemon-reload
    systemctl --user enable --now qwen-dictate.service
    systemctl --user restart qwen-dictate.service
    echo "==> systemd user service active (qwen-dictate.service)"
  fi

  # Hotkey: GNOME native custom keybinding works on Wayland and X11.
  if command -v gsettings >/dev/null 2>&1 && gsettings list-schemas 2>/dev/null | grep -qx "org.gnome.settings-daemon.plugins.media-keys"; then
    python3 "${REPO_DIR}/scripts/gnome_hotkey.py" --binding "${HOTKEY}" --command "${BIN_DIR}/qwen-dictate toggle"
  else
    echo "WARNING: gsettings/GNOME not found. Manually bind a shortcut to:"
    echo "  ${BIN_DIR}/qwen-dictate toggle"
  fi
}

# bootout returns before launchd has removed the old service, and bootstrap fails until
# then: retry, or the daemon stays off. launchd kills a service that does not stop
# within 20 seconds, so 30 seconds are always enough.
load_launch_agent() {
  local domain="$1" label="$2" plist="$3" error=""
  launchctl bootout "${domain}/${label}" 2>/dev/null || true
  for _ in {1..60}; do
    if error="$(launchctl bootstrap "${domain}" "${plist}" 2>&1)"; then
      return 0
    fi
    sleep 0.5
  done
  echo "ERROR: launchd did not load ${label}, so the dictation daemon is not running: ${error}" >&2
  return 1
}

setup_macos() {
  local app_dir="${DATA_DIR}/QwenDictate.app"
  local macos_dir="${app_dir}/Contents/MacOS"
  local log_dir="${DATA_DIR}/logs"
  local plist_path="${HOME}/Library/LaunchAgents/dev.andrea.qwen-dictate.plist"

  mkdir -p "${macos_dir}" "${log_dir}" "${HOME}/Library/LaunchAgents"

  cat > "${app_dir}/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>QwenDictate</string>
  <key>CFBundleDisplayName</key><string>Qwen Dictate</string>
  <key>CFBundleIdentifier</key><string>dev.andrea.qwen-dictate</string>
  <key>CFBundleExecutable</key><string>QwenDictate</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleVersion</key><string>0.1.0</string>
  <key>LSUIElement</key><true/>
  <key>NSMicrophoneUsageDescription</key><string>Qwen Dictate records your voice to transcribe it locally with Qwen3-ASR.</string>
</dict>
</plist>
EOF

  cat > "${macos_dir}/QwenDictate" <<EOF
#!/bin/bash
export PATH="\$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
exec "${VENV_DIR}/bin/python" -m qwen_dictate.server
EOF
  chmod +x "${macos_dir}/QwenDictate"

  if command -v codesign >/dev/null 2>&1; then
    codesign --force --sign - "${app_dir}" 2>/dev/null || true
  fi

  cat > "${plist_path}" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>dev.andrea.qwen-dictate</string>
  <key>ProgramArguments</key>
  <array>
    <string>${macos_dir}/QwenDictate</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>${log_dir}/daemon.log</string>
  <key>StandardErrorPath</key><string>${log_dir}/daemon.err.log</string>
</dict>
</plist>
EOF

  local uid
  uid="$(id -u)"
  load_launch_agent "gui/${uid}" dev.andrea.qwen-dictate "${plist_path}"
  launchctl kickstart -k "gui/${uid}/dev.andrea.qwen-dictate" || true

  # Hammerspoon Lua module + managed block in init.lua
  local hs_dir="${HOME}/.hammerspoon"
  mkdir -p "${hs_dir}"
  cp "${REPO_DIR}/hotkey/qwen-dictate.lua" "${hs_dir}/qwen-dictate.lua"
  cp "${REPO_DIR}/hotkey/qwen-dictate-overlay.lua" "${hs_dir}/qwen-dictate-overlay.lua"

  local lua_call
  lua_call="$(python3 - "$HOTKEY" <<'PY'
import sys
parts = [p.strip().lower() for p in sys.argv[1].split("+") if p.strip()]
mods_map = {"ctrl": "ctrl", "control": "ctrl", "alt": "alt", "shift": "shift", "cmd": "cmd", "command": "cmd", "super": "cmd", "meta": "cmd"}
mods = []
key = "space"
for p in parts:
    if p in mods_map and mods_map[p] not in mods:
        mods.append(mods_map[p])
    else:
        key = p
mods_lua = ", ".join(f'"{m}"' for m in mods)
print(f'require("qwen-dictate").bind({{{mods_lua}}}, "{key}")')
PY
)"

  python3 - "${hs_dir}/init.lua" "${lua_call}" <<'PY'
import sys
from pathlib import Path

init_path = Path(sys.argv[1])
lua_call = sys.argv[2]
begin = "-- BEGIN qwen-dictate (managed by setup.sh)"
end = "-- END qwen-dictate"
block = f"{begin}\n{lua_call}\n{end}"

existing = init_path.read_text(encoding="utf-8") if init_path.exists() else ""
if begin in existing and end in existing:
    start = existing.index(begin)
    stop = existing.index(end) + len(end)
    new = existing[:start] + block + existing[stop:]
else:
    new = existing.rstrip() + ("\n\n" if existing.strip() else "") + block + "\n"
init_path.write_text(new, encoding="utf-8")
PY

  # Hammerspoon has no built-in reload URL: restart it so it loads the new module.
  if pgrep -x Hammerspoon >/dev/null; then
    killall Hammerspoon || true
    for _ in 1 2 3 4 5 6 7 8 9 10; do
      pgrep -x Hammerspoon >/dev/null || break
      sleep 0.3
    done
  fi
  open -g -a Hammerspoon || true
}

# macOS never lets an installer grant Accessibility, and without it Hammerspoon's
# simulated Cmd+V is dropped silently: take the user straight to the right pane.
open_accessibility_settings() {
  open "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility" 2>/dev/null ||
    echo "WARNING: could not open System Settings, open the Accessibility pane manually." >&2
}

if [ "$OS_NAME" = "Darwin" ]; then
  setup_macos
  cat <<EOF

=====================================================================
Installation complete!

REQUIRED steps on macOS (first time only):
  1. Accessibility: System Settings is opening now on
     Privacy & Security -> Accessibility. Turn on "Hammerspoon".
     Without it the hotkey records and transcribes, but the text is
     never pasted. If it is already on, there is nothing to do.
  2. Microphone: on the first recording macOS asks for access for
     "QwenDictate" (or enable it in Privacy & Security -> Microphone).
  3. Automation (iTerm2 only): on the first dictation allow "Hammerspoon" to
     control "iTerm", so the text goes to the session where you started.
  4. If the hotkey does not respond, check in Keyboard -> Keyboard Shortcuts
     -> Input Sources that it is not already used to switch input source.

Open OpenCode or Claude Code in a terminal, press the hotkey (${HOTKEY}) to start,
speak, then press it again to transcribe and paste into the input bar.
Diagnostics: ${BIN_DIR}/qwen-dictate doctor
=====================================================================
EOF
  open_accessibility_settings
else
  setup_linux
  echo
  echo "====================================================================="
  echo "Installation complete!"
  echo "Hotkey: ${HOTKEY} -> ${BIN_DIR}/qwen-dictate toggle"
  echo "Diagnostics: ${BIN_DIR}/qwen-dictate doctor"
  echo "Wait for the model to load (qwen-dictate status) before first use."
  echo "====================================================================="
fi
