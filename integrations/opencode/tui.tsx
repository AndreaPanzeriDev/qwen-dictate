/** @jsxImportSource @opentui/solid */
import { Plugin } from "@opencode/plugin/tui"
import { createSignal, Show } from "solid-js"

// Qwen Dictate indicator for OpenCode TUI.
// Invisible when idle; shows a live timer right next to the prompt input while
// recording or transcribing with the local qwen-dictate daemon.

const BASE_URL = process.env.QWEN_DICTATE_URL || "http://127.0.0.1:8765"
const SPINNER_FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]

function formatElapsed(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds))
  const mm = String(Math.floor(s / 60)).padStart(2, "0")
  const ss = String(s % 60).padStart(2, "0")
  return `${mm}:${ss}`
}

export default Plugin.define({
  id: "qwen-dictate.indicator",
  setup(context) {
    const [mode, setMode] = createSignal<"idle" | "recording" | "transcribing">("idle")
    const [since, setSince] = createSignal<number>(Date.now())
    const [now, setNow] = createSignal<number>(Date.now())
    const [tick, setTick] = createSignal<number>(0)
    let busy = false

    const poll = async () => {
      if (busy) return
      busy = true
      try {
        const res = await fetch(`${BASE_URL}/status`, { signal: AbortSignal.timeout(900) })
        if (res.ok) {
          const data: any = await res.json()
          const st = data.state === "recording" || data.state === "transcribing" ? data.state : "idle"
          const prev = mode()
          setMode(st)
          if (st !== prev) {
            setSince(data.state_since ? Number(data.state_since) * 1000 : Date.now())
          } else if (st !== "idle" && data.state_since) {
            setSince(Number(data.state_since) * 1000)
          }
        }
      } catch {
        setMode("idle")
      } finally {
        busy = false
      }
    }

    void poll()
    const pollTimer = setInterval(() => void poll(), 1000)
    const animTimer = setInterval(() => {
      setNow(Date.now())
      setTick((t) => (t + 1) % SPINNER_FRAMES.length)
    }, 120)

    const active = () => mode() !== "idle"
    const elapsed = () => formatElapsed((now() - since()) / 1000)

    context.ui.slot({
      append: "prompt.footer",
      render: () => (
        <Show when={active()} fallback={null}>
          <Show
            when={mode() === "recording"}
            fallback={<text bg="#b45309" fg="#ffffff">{`    ${SPINNER_FRAMES[tick()]}    `}</text>}
          >
            <text bg="#b91c1c" fg="#ffffff">{` ● ${elapsed()} `}</text>
          </Show>
        </Show>
      ),
    })

    return () => {
      clearInterval(pollTimer)
      clearInterval(animTimer)
    }
  },
})
