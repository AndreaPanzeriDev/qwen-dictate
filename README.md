# qwen-dictate 🎙️

Dettatura **locale** attivabile con una combinazione di tasti, pensata per dettare prompt direttamente nella barra di input di **OpenCode**, **Claude Code** (e in qualsiasi altro terminale o applicazione).

Usa il modello **Qwen3-ASR-1.7B** (`Qwen/Qwen3-ASR-1.7B-hf`, supporto nativo Transformers) su **macOS** e **Ubuntu Linux** (Wayland e X11), senza inviare audio a servizi cloud.

## Come funziona

1. Premi la hotkey (**Ctrl+Alt+Space** di default) → parte la registrazione dal microfono.
2. Detta il tuo prompt (supporta auto-rilevamento della lingua, inclusi italiano e inglese tecnico).
3. Ripremi la stessa hotkey → la registrazione si interrompe, Qwen3-ASR traspira il parlato in **1–3 secondi** e il testo viene **incollato direttamente nel terminale attivo** (riga singola, così OpenCode e Claude Code non lo trasformano in un allegato multilinea).
4. Il testo resta nella barra di input: puoi correggerlo e poi premere Invio tu (non viene mai inviato automaticamente di default).

Il modello resta caricato in memoria in un **daemon locale persistente** (`127.0.0.1:8765`): non devi aspettare il caricamento di 4 GB di pesi a ogni frase.

## Indicatori di registrazione e testo sempre visibile

`setup.sh` configura automaticamente (preservando tutte le tue altre impostazioni e salvando un backup dei valori originali per `uninstall.sh`):

### OpenCode
- **Testo in chiaro (niente chip `[Pasted ~N lines]`)**: in `~/.config/opencode/cli.json` imposta `"prompt": { "paste": "full" }`. Per impostazione predefinita OpenCode trasforma in chip anche i testi su riga singola oltre **150 caratteri**; con `"full"` il dettato viene sempre inserito per intero nella barra e puoi leggerlo e correggerlo prima di premere Invio.
  - Nota: l'impostazione vale anche per i paste manuali che fai normalmente in OpenCode. Per ripristinare il comportamento precedente basta togliere `"prompt.paste"` o rimetterlo a `"compact"`.
- **Indicatore dentro l'interfaccia**: installa un piccolo plugin TUI in `~/.config/opencode/plugins/qwen-dictate/` che interroga il daemon locale ogni secondo. È **completamente invisibile quando non registri** e mostra nel footer della barra di input un badge rosso `● MM:SS` (solo pallino e cronometro) durante la registrazione, oppure un **badge ambra della stessa identica larghezza** con la **spinner animata centrata** (`⠋ ⠙ ⠹ …`) durante la trascrizione — senza testo, quindi indipendente dalla lingua e senza cambiamenti di dimensione del badge. Funziona identico su Linux e macOS.

### Claude Code
- **Paste in chiaro**: per impostazione predefinita Claude Code non compatta i testi sotto gli **800 caratteri** e massimo 3 righe, quindi i dettati normali sono già inseriti interi. Se detti testi oltre 750 caratteri il daemon **non ripristina subito la clipboard**: in caso di chip `[Pasted text #N]` ti basta ripremere `Ctrl+Shift+V` per espanderlo in chiaro sul posto.
- **Indicatore nativo `statusLine`**: in `~/.claude/settings.json` aggiunge una `statusLine` che esegue `qwen-dictate statusline` ogni secondo (`refreshInterval: 1`). Mostra il badge rosso `● MM:SS` mentre registri e il badge ambra della stessa larghezza con la spinner animata centrata durante la trascrizione, senza parole; **non stampa nulla quando è inattivo**. Funziona identico su Linux e macOS.

## Requisiti

- **Ubuntu / Linux**: Ubuntu 22.04+ (testato su Ubuntu con GNOME Wayland). Dipendenze di sistema: `libportaudio2`, `libsndfile1`, `wl-clipboard` (o `xclip`), `libnotify-bin` — `setup.sh` le installa automaticamente solo se mancano.
- **macOS**: Apple Silicon consigliato (usa GPU Metal via **MPS**; funziona anche Intel su CPU, magari con il modello `0.6B`). Richiede [Homebrew](https://brew.sh) e installa `portaudio` e [Hammerspoon](https://www.hammerspoon.org/).
- **GPU / RAM**:
  - Linux NVIDIA con ~5 GB di VRAM liberi (es. RTX 3060 Ti 8GB) oppure CPU.
  - macOS Apple Silicon con almeno 16 GB di RAM unificata consigliati.
- Per macOS Intel o PC molto lenti puoi usare il modello più leggero `Qwen/Qwen3-ASR-0.6B-hf`.
- Connessione internet per il download iniziale del modello (~4 GB) da Hugging Face. I pesi restano in cache Hugging Face (`~/.cache/huggingface`).

## Installazione

### Metodo 1: clone e setup

```bash
git clone https://github.com/AndreaPanzeriDev/qwen-dictate.git
cd qwen-dictate
./setup.sh
```

### Metodo 2: one-liner (clona automaticamente la repo)

```bash
curl -fsSL https://raw.githubusercontent.com/AndreaPanzeriDev/qwen-dictate/main/setup.sh | bash
```

Opzioni utili di `setup.sh`:

```bash
./setup.sh --hotkey f8                               # cambia scorciatoia
./setup.sh --model Qwen/Qwen3-ASR-0.6B-hf            # modello più leggero/veloce
```

`setup.sh` è **idempotente**: puoi rilanciarlo dopo un `git pull` per aggiornare codice e servizio.

## Configurazione post-installazione specifica per OS

### Ubuntu GNOME (Wayland o X11)

Tutto è automatico:
- Il servizio gira come unità systemd utente: `systemctl --user status qwen-dictate`.
- La scorciatoia viene registrata nelle scorciatoie personalizzate di GNOME (`gsettings`), quindi funziona nativamente anche su **Wayland**.
- Il testo viene copiato negli appunti (`wl-copy` o `xclip`) e incollato con `Ctrl+Shift+V` tramite una tastiera virtuale su `/dev/uinput` (funziona su Wayland senza `ydotool` né permessi root se logind concede l'accesso a `/dev/uinput`, come su Ubuntu standard).

Se usi **KDE, i3, Sway** o un altro DE, `setup.sh` installa daemon e wrapper ma stampa il comando da associare manualmente alla tua scorciatoia preferita:

```
/home/TUO_UTENTE/.local/bin/qwen-dictate toggle
```
(Per Sway/i3: `bindsym Ctrl+Alt+space exec /home/TUO_UTENTE/.local/bin/qwen-dictate toggle`.)

> Nota paste: `Ctrl+Shift+V` è lo standard dei terminali Linux (GNOME Terminal, Ptyxis, Kitty, Alacritty, WezTerm). Se usi il terminale integrato di **VS Code** (dove il paste predefinito è spesso `Ctrl+V`), puoi cambiarlo con `QWEN_DICTATE_PASTE_KEYS="ctrl+v"` in `config.env`.

### macOS

`setup.sh` crea:
- un piccolo `.app` wrapper (`QwenDictate.app`) eseguito da un **LaunchAgent** (`dev.andrea.qwen-dictate`), così macOS può attribuire correttamente il permesso Microfono;
- la configurazione di **Hammerspoon** (`~/.hammerspoon/qwen-dictate.lua` + blocco gestito in `init.lua`) che intercetta la hotkey, suona e incolla con `Cmd+V` nell'app attiva, con una piccola icona `🎙️` nella menu bar durante la registrazione (l'indicatore completo rosso/giallo è già dentro OpenCode e Claude Code).

**Permessi da concedere (solo la prima volta):**
1. **Accessibilità**: *System Settings → Privacy & Security → Accessibility* → abilita **Hammerspoon**.
2. **Microfono**: al primo dettato macOS mostrerà il prompt per **QwenDictate** → *Consenti* (verifica poi in *Privacy & Security → Microphone*).
3. Se `Ctrl+Alt+Space` non scatta, controlla *System Settings → Keyboard → Keyboard Shortcuts → Input Sources* che non sia già associata al cambio sorgente input (o usa `./setup.sh --hotkey f8`).

Log daemon macOS: `~/Library/Application Support/qwen-dictate/logs/daemon.log`.

## Uso e comandi utili

```bash
qwen-dictate toggle             # avvia / ferma+trascrivi (è ciò che chiama la hotkey)
qwen-dictate cancel             # annulla la registrazione in corso senza incollare nulla
qwen-dictate status             # stato daemon, stato modello, device in uso
qwen-dictate devices            # elenca i microfoni disponibili (per scegliere il device giusto)
qwen-dictate transcribe file.wav  # trascrivi un file audio sfruttando il modello già caricato
qwen-dictate doctor             # diagnostica completa (GPU, microfono, permessi, hotkey, daemon)
```

Se `~/.local/bin` non è nel tuo `PATH`, aggiungi al tuo `~/.bashrc` o `~/.zshrc`:
```bash
export PATH="$HOME/.local/bin:$PATH"
```

## Personalizzazione

Modifica `~/.config/qwen-dictate/config.env` e riavvia il servizio:

| Variabile | Default | Descrizione |
|---|---|---|
| `QWEN_DICTATE_MODEL` | `Qwen/Qwen3-ASR-1.7B-hf` | Checkpoint Hugging Face (anche `0.6B-hf`) |
| `QWEN_DICTATE_DEVICE` | `auto` | `auto` (cuda → mps → cpu), `cuda`, `mps`, `cpu` |
| `QWEN_DICTATE_LANGUAGE` | `auto` | `auto` oppure `it`, `en`, `Italian`, `English`… |
| `QWEN_DICTATE_PROMPT` | vocabolario dev | Contesto/hotwords per migliorare nomi tecnici (es. `Vocabulary: OpenCode, Claude Code, ...`) |
| `QWEN_DICTATE_INPUT_DEVICE` | *(vuoto)* | Indice o sottostringa nome del microfono (vedi `qwen-dictate devices`) |
| `QWEN_DICTATE_PASTE_KEYS` | `ctrl+shift+v` (Linux), `cmd+v` (macOS) | Scelta del tasto di incolla simulato |
| `QWEN_DICTATE_AUTO_ENTER` | `false` | Se `true`, preme Invio subito dopo aver incollato |
| `QWEN_DICTATE_MAX_SECONDS` | `300` | Dopo questo tempo la registrazione si ferma e trascrive da sola |
| `QWEN_DICTATE_SOUNDS` | `true` | Cue sonori inizio/fine |
| `QWEN_DICTATE_HOTKEY` | `ctrl+alt+space` | Hotkey mostrata nei messaggi dell'indicatore |

Dopo aver modificato `config.env`:
- **Linux**: `systemctl --user restart qwen-dictate`
- **macOS**: `launchctl kickstart -k gui/$(id -u)/dev.andrea.qwen-dictate`

## Disinstallazione

```bash
./uninstall.sh          # rimuove daemon, hotkey e venv (conserva config e cache HF)
./uninstall.sh --purge  # rimuove anche la configurazione
```

## Licenza

MIT. Modello Qwen3-ASR rilasciato da Qwen (Alibaba Cloud) sotto licenza Apache-2.0.
