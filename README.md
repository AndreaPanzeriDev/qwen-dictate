# qwen-dictate 🎙️

**Local** dictation triggered by a keyboard shortcut, designed for dictating prompts straight into the input bar of **OpenCode**, **Claude Code** (and any other terminal or application).

It uses the **Qwen3-ASR-1.7B** model (`Qwen/Qwen3-ASR-1.7B-hf`, native Transformers support) on **macOS** and **Ubuntu Linux** (Wayland and X11), without sending any audio to cloud services.

## How it works

1. Press the hotkey (**Ctrl+Alt+Space** by default) → recording starts from the microphone.
2. Dictate your prompt (the language is auto-detected, including Italian and technical English).
3. Press the same hotkey again → recording stops, Qwen3-ASR transcribes your speech in **1–3 seconds** and the text is **inserted directly into the input bar** (on a single line, so OpenCode and Claude Code do not turn it into a multiline attachment). It goes back to the window — and in Warp to the exact tab — where you started dictating, even if you switched to another window or tab in the meantime ([details](#several-sessions-at-once)).
4. The text stays in the input bar: you can edit it and then press Enter yourself (it is never submitted automatically by default).

The model stays loaded in memory in a **persistent local daemon** (`127.0.0.1:8765`), so you do not have to wait for 4 GB of weights to load at every sentence. After 10 minutes without dictations it is unloaded to free that memory ([details](#memory-usage)).

## Recording indicators and always-visible text

`setup.sh` configures the following automatically (preserving all your other settings and saving a backup of the original values for `uninstall.sh`):

### OpenCode
- **Plain text (no `[Pasted ~N lines]` chip)**: sets `"prompt": { "paste": "full" }` in `~/.config/opencode/cli.json`. By default OpenCode also turns single-line text longer than **150 characters** into a chip; with `"full"` the dictated text is always inserted in full, so you can read and edit it before pressing Enter.
  - Note: this setting also applies to the manual pastes you normally do in OpenCode. To go back to the previous behavior, remove `"prompt.paste"` or set it back to `"compact"`.
- **Indicator inside the interface**: installs a small TUI plugin in `~/.config/opencode/plugins/qwen-dictate/` that polls the local daemon every second. It is **completely invisible when you are not recording**. In the footer of the input bar it shows a `● MM:SS` badge (just a dot and a timer, coral red by default) while recording, and a **badge of exactly the same width with a centered static symbol** (`•••` on blue by default) while transcribing. There is no text, so it is language-independent and never changes size. Colors and symbol can be changed in `config.toml` ([`[badge]`](#badge-appearance-and-symbol-badge)). It works identically on Linux and macOS.

### Claude Code
- **Plain text (no `[Pasted text #N]` chip)**: Claude Code collapses any single paste of more than **800 characters** and has no setting to turn this off. Longer dictations are therefore inserted as several consecutive pastes of up to 500 characters, so the text is always readable and editable, whatever its length.
- **Native `statusLine` indicator**: adds a `statusLine` to `~/.claude/settings.json` that runs `qwen-dictate statusline` every second (`refreshInterval: 1`). It shows the `● MM:SS` badge while recording and the same-width badge with the static `•••` symbol while transcribing, with no words or animations (same colors and symbol configured in `config.toml`); it **prints nothing when idle**. It works identically on Linux and macOS. If your `statusLine` is already a script of your own that runs `qwen-dictate`, `setup.sh` leaves it as it is.

### Several sessions at once

With several Claude Code or OpenCode sessions open, the one that counts is the one focused **when you start recording**:

| Where you start dictating | Badge | Text |
|---|---|---|
| **iTerm2** (macOS) | only in that session | always in that session, even if you move to another session or app; the clipboard is not touched |
| Other macOS apps | only in the sessions running in that app | pasted wherever the focus is when the transcription is ready |
| **Warp** + OpenCode (Linux/GNOME) | only in that tab | always in that tab, even if you switch to another tab or app; you stay on the target tab |
| Any window/app (Linux/GNOME with helper) | in every session | the original window is brought back to the front and receives the text, even if you moved elsewhere |
| Linux without GNOME helper | in every session | pasted wherever the focus is when the transcription is ready |

On Linux, `setup.sh` installs a tiny GNOME Shell helper extension (`qwen-dictate@andreapanzeri.dev`) that exposes the focused window and lets the daemon refocus it. GNOME Wayland requires **one logout/login** after installing it the first time; `qwen-dictate doctor` checks that the helper is active. If the helper is not loaded, dictation still works with the old focus-at-the-end behavior. After updating an existing installation, restart any OpenCode windows so they load the new TUI plugin.

Warp tabs are targeted individually: the OpenCode TUI plugin reports which Warp tab has focus, and Warp's own `WARP_TERMINAL_SESSION_UUID` / `warp://session/<uuid>` URI is used to return to that tab. Other tabs of Warp (plain shell, Claude Code) are also recognized through Warp's local tab state. Other terminals expose only the window on GNOME Wayland, not an individual tab, so in those terminals switching tabs inside the same window cannot be distinguished.

If the original iTerm2 session, Warp tab or window was closed in the meantime, the text is left in the clipboard and a message tells you so. Panes inside `tmux` count as a single session.

## Requirements

- **Ubuntu / Linux**: Ubuntu 22.04+ (tested on Ubuntu with GNOME Wayland). System dependencies: `libportaudio2`, `libsndfile1`, `wl-clipboard` (or `xclip`), `libnotify-bin`, and `gdbus` (`glib2.0-bin`, installed on standard Ubuntu) — `setup.sh` installs the missing audio/clipboard packages automatically.
- **macOS**: Apple Silicon recommended (uses the Metal GPU via **MPS**; Intel also works on CPU, preferably with the `0.6B` model). Requires [Homebrew](https://brew.sh) and installs `portaudio` and [Hammerspoon](https://www.hammerspoon.org/).
- **GPU / RAM**:
  - Linux: NVIDIA with ~5 GB of free VRAM (e.g. RTX 3060 Ti 8GB), or CPU.
  - macOS: Apple Silicon with at least 16 GB of unified memory recommended.
- On Intel Macs or very slow PCs you can use the lighter `Qwen/Qwen3-ASR-0.6B-hf` model.
- An internet connection for the initial model download (~4 GB) from Hugging Face. The weights stay in the Hugging Face cache (`~/.cache/huggingface`).

## Installation

### Method 1: clone and setup

```bash
git clone https://github.com/AndreaPanzeriDev/qwen-dictate.git
cd qwen-dictate
./setup.sh
```

### Method 2: one-liner (clones the repo automatically)

```bash
curl -fsSL https://raw.githubusercontent.com/AndreaPanzeriDev/qwen-dictate/main/setup.sh | bash
```

Useful `setup.sh` options:

```bash
./setup.sh --hotkey f8                               # change the shortcut
./setup.sh --model Qwen/Qwen3-ASR-0.6B-hf            # lighter/faster model
```

`setup.sh` is **idempotent**: you can run it again after a `git pull` to update the code and the service.

## OS-specific post-installation

### Ubuntu GNOME (Wayland or X11)

Everything is automatic:
- The service runs as a systemd user unit: `systemctl --user status qwen-dictate`.
- The shortcut is registered in GNOME's custom shortcuts (`gsettings`), so it also works natively on **Wayland**.
- The GNOME Shell window helper extension is installed in `~/.local/share/gnome-shell/extensions/qwen-dictate@andreapanzeri.dev/`; on GNOME Wayland **log out and back in once** after the first setup so GNOME Shell loads it (`qwen-dictate doctor` confirms it is active).
- The text is copied to the clipboard (`wl-copy` or `xclip`) and pasted with `Ctrl+Shift+V` through a virtual keyboard on `/dev/uinput` (works on Wayland without `ydotool` or root permissions if logind grants access to `/dev/uinput`, as on standard Ubuntu).

If you use **KDE, i3, Sway** or another desktop environment, `setup.sh` installs the daemon and the wrapper but prints the command to bind manually to your preferred shortcut:

```
/home/YOUR_USER/.local/bin/qwen-dictate toggle
```
(For Sway/i3: `bindsym Ctrl+Alt+space exec /home/YOUR_USER/.local/bin/qwen-dictate toggle`.)

> Paste note: `Ctrl+Shift+V` is the standard in Linux terminals (GNOME Terminal, Ptyxis, Kitty, Alacritty, WezTerm). If you use the integrated terminal in **VS Code** (where the default paste is often `Ctrl+V`), you can change it with `paste_keys = "ctrl+v"` in `config.toml`.

### macOS

`setup.sh` creates:
- a small wrapper `.app` (`QwenDictate.app`) run by a **LaunchAgent** (`dev.andrea.qwen-dictate`), so macOS can attribute the Microphone permission correctly;
- the **Hammerspoon** configuration (`~/.hammerspoon/qwen-dictate.lua` + a managed block in `init.lua`), which catches the hotkey and inserts the text (written directly into the session in iTerm2, pasted with `Cmd+V` in other apps), with a small `🎙️` icon in the menu bar while recording (the full badge is already inside OpenCode and Claude Code).

**Permissions to grant (first time only):**
1. **Accessibility**: when it finishes, `setup.sh` automatically opens *System Settings → Privacy & Security → Accessibility*. Turn on **Hammerspoon** there. macOS does not allow an installer to do this for you.
2. **Microphone**: on the first dictation macOS shows the prompt for **QwenDictate** → *Allow* (you can check it later in *Privacy & Security → Microphone*).
3. **Automation** (only if you use iTerm2): on the first dictation macOS asks whether **Hammerspoon** can control **iTerm** → *Allow*. It is used to recognize the session you are in and to write the text there. If you deny it, the text is pasted wherever the focus is (you can change this in *Privacy & Security → Automation*).
4. If `Ctrl+Alt+Space` does not trigger, check in *System Settings → Keyboard → Keyboard Shortcuts → Input Sources* that it is not already assigned to switching the input source (or use `./setup.sh --hotkey f8`).

macOS daemon logs: `~/Library/Application Support/qwen-dictate/logs/` (`daemon.err.log` contains the transcriptions and errors, `daemon.log` the HTTP requests).

#### The hotkey works but no text appears

This almost always means that Hammerspoon does not have the Accessibility permission: recording and transcription work, but macOS silently blocks the simulated `Cmd+V`. Open the right pane with:

```bash
open "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
```

Turn on **Hammerspoon** and try again. If it is already on, remove it with **−**, add it back from `/Applications`, then quit and reopen Hammerspoon.

#### "The daemon is not responding"

Hammerspoon caught the hotkey, but the daemon that records and transcribes is not running. If you have just restarted it, wait a few seconds and try again. Otherwise load the service:

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/dev.andrea.qwen-dictate.plist
```

If the command fails with `5: Input/output error`, the service is probably already loaded: restart it with `launchctl kickstart -k gui/$(id -u)/dev.andrea.qwen-dictate` and look for the cause in `daemon.err.log`.

#### Applying changes to the code

The daemon runs the Python code directly from the repository, so there is no need to run `setup.sh` again for every change:

| What changed | What to do |
|---|---|
| Python code | `launchctl kickstart -k gui/$(id -u)/dev.andrea.qwen-dictate` |
| Lua files in `hotkey/` | copy them to `~/.hammerspoon/`, then quit and reopen Hammerspoon |
| Dependencies or hotkey | `./setup.sh` |

## Usage and useful commands

```bash
qwen-dictate toggle             # start / stop+transcribe (on macOS it prints the text without pasting it)
qwen-dictate cancel             # cancel the current recording without pasting anything
qwen-dictate status             # daemon status, model status, device in use
qwen-dictate devices            # list available microphones (to pick the right device)
qwen-dictate transcribe file.wav  # transcribe an audio file using the already loaded model
qwen-dictate doctor             # diagnostics (GPU, microphone, daemon; on Linux also paste and hotkey)
```

If `~/.local/bin` is not in your `PATH`, add this to your `~/.bashrc` or `~/.zshrc`:
```bash
export PATH="$HOME/.local/bin:$PATH"
```

## Customization (`config.toml`)

All the main settings live in a single, readable, commented file:

```
~/.config/qwen-dictate/config.toml
```

(If you are coming from an earlier version, any custom values already in `config.env` are imported automatically when `config.toml` is first created; `config.env` is still supported as an intermediate layer.)

### Instant live reload
Changes to **[badge]** and **[sounds]** are detected automatically and applied **within ~1 second without restarting anything** (daemon, OpenCode or Claude Code). Language and technical prompt are also re-read at every dictation.

### Badge appearance and symbol (`[badge]`)
| Key | Default | Description |
|---|---|---|
| `recording_bg` | `"#e11d48"` | Background color of the recording badge (`#RRGGBB`) |
| `recording_fg` | `"#ffffff"` | Text/dot color of the recording badge |
| `transcribing_bg` | `"#3b82f6"` | Background color of the transcribing badge |
| `transcribing_fg` | `"#ffffff"` | Color of the transcribing symbol |
| `transcribing_icon` | `"•••"` | **Static** symbol shown while transcribing (no animation). Examples: `"•••"`, `"◌"`, `"○"`, `"..."`, `"◐"` |

While recording, the badge shows **`● MM:SS`**; while transcribing, it shows **the static `transcribing_icon` symbol centered in a badge of exactly the same width** (and it is invisible when idle). There are no animations in any state.

### Sounds (`[sounds]`)
| Key | Default | Description |
|---|---|---|
| `enabled` | `true` | Master switch for all sounds |
| `on_start` | `true` | Sound when recording **starts** |
| `on_finish` | `true` | Sound when it **finishes** (transcription complete and text ready) |
| `on_error` | `true` | Sound on error or when no speech is detected |
| `tone_preset` | `"default"` | Built-in tones: `"default"`, `"chime"`, `"soft"`, `"pop"` |
| `start_file` | `""` | Path to **your own audio file** for the start (`.wav`, `.aiff`, `.mp3`, `.ogg`) — if set, it takes precedence over the preset |
| `finish_file` | `""` | Path to **your own audio file** for the finish |
| `error_file` | `""` | Path to **your own audio file** for errors |

Quick example: to use your own sound at the end and no sound at the start, set:
```toml
[sounds]
enabled = true
on_start = false
on_finish = true
finish_file = "/home/you/Sounds/ding.wav"   # on macOS: "/Users/you/Sounds/ding.aiff"
```

### Model and other settings (top-level keys)
`model`, `device` (`auto`/`cuda`/`mps`/`cpu`), `language` (`auto`/`Italian`/`English`…), `prompt` (technical vocabulary), `hotkey`, `unload_after_minutes` ([see below](#memory-usage)), `input_device` (microphone index or name from `qwen-dictate devices`), `max_seconds`, `paste_keys` (`ctrl+shift+v`, or `ctrl+v` in VS Code), `auto_enter`, `notifications`.

Only `model` and `device` require restarting the service to reload the weights:
- **Linux**: `systemctl --user restart qwen-dictate`
- **macOS**: `launchctl kickstart -k gui/$(id -u)/dev.andrea.qwen-dictate`

### Memory usage

With the 1.7B model on Apple Silicon the daemon uses about 5 GB while in use and about 0.5 GB once the model is unloaded. Unloading happens after `unload_after_minutes` (default `10`) without dictations; the next dictation starts recording immediately and takes a few seconds longer to transcribe, because the model is loaded again. Set `unload_after_minutes = 0` to always keep it in memory, or use the lighter `Qwen/Qwen3-ASR-0.6B-hf` model. If your `config.toml` does not have this key yet, add it at the top, before `[badge]`.

## Uninstallation

```bash
./uninstall.sh          # removes the daemon, hotkey and venv (keeps the config and the HF cache)
./uninstall.sh --purge  # also removes the configuration
```

## License

MIT. The Qwen3-ASR model is released by Qwen (Alibaba Cloud) under the Apache-2.0 license.
