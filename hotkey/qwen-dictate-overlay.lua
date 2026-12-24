-- On-screen badge (top right) for apps where qwen-dictate has no indicator in the
-- text input: Discord, WhatsApp, browsers, Codex, plain shells... Same look as the
-- one inside Claude Code and OpenCode, with the colors and symbol of config.toml.

local M = {}

local WIDTH, HEIGHT, MARGIN = 88, 30, 12

-- Terminals that can tell which TTY has the focus. Anywhere else we cannot know
-- what is running in the focused tab, so the on-screen badge is shown.
local FOCUSED_TTY = {
  ["com.googlecode.iterm2"] = "tty of current session of current window",
  ["com.apple.Terminal"] = "tty of selected tab of front window",
  ["com.mitchellh.ghostty"] = "tty of focused terminal of selected tab of front window",
}
local HAS_OWN_BADGE = { claude = true, opencode = true }

local canvas = nil
local timer = nil

local function focusedInputHasOwnBadge()
  local app = hs.application.frontmostApplication()
  local bundleId = app and app:bundleID()
  local property = bundleId and FOCUSED_TTY[bundleId]
  if not property then
    return false
  end
  local ok, device = hs.osascript.applescript(
    string.format('tell application id "%s" to %s', bundleId, property)
  )
  local tty = ok and type(device) == "string" and device:match("^/dev/(ttys%d+)$")
  if not tty then
    return false
  end
  local processes = hs.execute("/bin/ps -o stat=,comm= -t " .. tty) or ""
  for stat, command in processes:gmatch("(%S+)[ \t]+([^\n]+)") do
    -- "+" marks what is in the foreground, i.e. what receives the text.
    local name = command:gsub("%s+$", ""):match("[^/]+$")
    if stat:find("+", 1, true) and HAS_OWN_BADGE[name] then
      return true
    end
  end
  return false
end

local function draw(status)
  local ui = status.ui
  local recording = status.state == "recording"
  local label = ui.transcribing_icon
  if recording then
    local seconds = math.max(0, math.floor(hs.timer.secondsSinceEpoch() - status.state_since))
    label = string.format("● %02d:%02d", seconds // 60, seconds % 60)
  end

  if not canvas then
    -- Screen with the focused window, below the menu bar.
    local screen = hs.screen.mainScreen():frame()
    canvas = hs.canvas.new({ x = screen.x + screen.w - WIDTH - MARGIN, y = screen.y + MARGIN, w = WIDTH, h = HEIGHT })
    canvas:level("overlay")
    canvas:behavior({ "canJoinAllSpaces", "stationary", "fullScreenAuxiliary" })
  end
  canvas:replaceElements({
    type = "rectangle",
    action = "fill",
    fillColor = { hex = recording and ui.recording_bg or ui.transcribing_bg },
    roundedRectRadii = { xRadius = HEIGHT / 2, yRadius = HEIGHT / 2 },
  }, {
    type = "text",
    text = label,
    textFont = "Menlo-Bold",
    textSize = 13,
    textAlignment = "center",
    textColor = { hex = recording and ui.recording_fg or ui.transcribing_fg },
    frame = { x = 0, y = 7, w = WIDTH, h = HEIGHT - 7 },
  })
  canvas:show()
end

function M.stop()
  if timer then
    timer:stop()
    timer = nil
  end
  if canvas then
    canvas:delete()
    canvas = nil
  end
end

-- Call when a recording starts: follows the daemon state until it is idle again.
function M.start(baseUrl)
  M.stop()
  if focusedInputHasOwnBadge() then
    return
  end
  local own
  local function refresh()
    hs.http.asyncGet(baseUrl .. "/status", {}, function(code, body)
      if timer ~= own then
        return -- stopped or restarted while the request was in flight
      end
      local ok, status = pcall(hs.json.decode, body)
      if code == 200 and ok and status and status.state ~= "idle" then
        draw(status)
      else
        M.stop()
      end
    end)
  end
  own = hs.timer.doEvery(0.5, refresh)
  timer = own
  refresh()
end

return M
