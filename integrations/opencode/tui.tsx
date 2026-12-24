/** @jsxImportSource @opentui/solid */
import { Plugin } from "@opencode/plugin/tui"
import { createSignal, Show } from "solid-js"

// Qwen Dictate indicator for OpenCode TUI.
// Invisible when idle; shows a dot+timer badge while recording and a centered
// animated indicator of the exact same badge width while transcribing.
// Colors and animation preset come from ~/.config/qwen-dictate/config.toml via /status.

const BASE_URL = process.env.QWEN_DICTATE_URL || "http://127.0.0.1:8765"

const DEFAULT_UI = {
  recording_bg: "#e11d48",
  recording_fg: "#ffffff",
  transcribing_bg: "#3b82f6",
  transcribing_fg: "#ffffff",
  transcribing_icon: "•••",
}

// Same rule as is_dictation_target() in qwen_dictate/statusline.py: show the badge
// only where the dictation started, or everywhere when the origin is unknown.
function isDictationTarget(target: any): boolean {
  if (!target) return true
  if (target.session) return (process.env.ITERM_SESSION_ID || "").split(":").pop() === target.session
  const ownApp = process.env.__CFBundleIdentifier
  return !ownApp || !target.app || ownApp === target.app
}

function formatElapsed(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds))
  const mm = String(Math.floor(s / 60)).padStart(2, "0")
  const ss = String(s % 60).padStart(2, "0")
  return `${mm}:${ss}`
}

function centerText(text: string, width: number): string {
  const gap = Math.max(0, width - text.length)
  const left = Math.floor(gap / 2)
  const right = gap - left
  return " ".repeat(left) + text + " ".repeat(right)
}

export default Plugin.define({
  id: "qwen-dictate.indicator",
  setup(context) {
    const [mode, setMode] = createSignal<"idle" | "recording" | "transcribing">("idle")
    const [since, setSince] = createSignal<number>(Date.now())
    const [now, setNow] = createSignal<number>(Date.now())
    const [ui, setUi] = createSignal<typeof DEFAULT_UI>(DEFAULT_UI)
    let lastUiJson = JSON.stringify(DEFAULT_UI)
    let busy = false

    const poll = async () => {
      if (busy) return
      busy = true
      try {
        const res = await fetch(`${BASE_URL}/status`, { signal: AbortSignal.timeout(900) })
        if (res.ok) {
          const data: any = await res.json()
          const running = data.state === "recording" || data.state === "transcribing"
          const st = running && isDictationTarget(data.target) ? data.state : "idle"
          const prev = mode()
          setMode(st)
          if (st !== prev) {
            setSince(data.state_since ? Number(data.state_since) * 1000 : Date.now())
          } else if (st !== "idle" && data.state_since) {
            setSince(Number(data.state_since) * 1000)
          }
          if (data.ui) {
            const u = { ...DEFAULT_UI, ...data.ui }
            const j = JSON.stringify(u)
            if (j !== lastUiJson) {
              lastUiJson = j
              setUi(u)
            }
          }
        }
      } catch {
        setMode("idle")
      } finally {
        busy = false
      }
    }

    void poll()
    const pollTimer = setInterval(() => {
      setNow(Date.now())
      void poll()
    }, 1000)

    const active = () => mode() !== "idle"
    const elapsed = () => formatElapsed((now() - since()) / 1000)

    context.ui.slot({
      append: "prompt.footer",
      render: () => (
        <Show when={active()} fallback={null}>
          <Show
            when={mode() === "recording"}
            fallback={
              <text bg={ui().transcribing_bg} fg={ui().transcribing_fg}>
                {() => {
                  const innerW = `● ${elapsed()}`.length
                  return ` ${centerText(ui().transcribing_icon || "•••", innerW)} `
                }}
              </text>
            }
          >
            <text bg={ui().recording_bg} fg={ui().recording_fg}>{` ● ${elapsed()} `}</text>
          </Show>
        </Show>
      ),
    })

    return () => clearInterval(pollTimer)
  },
})
