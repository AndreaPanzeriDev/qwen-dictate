-- On-screen badge (top right) for apps where qwen-dictate has no indicator in the
-- text input: Discord, WhatsApp, browsers, Codex, plain shells... Same look as the
-- one inside Claude Code and OpenCode, with the colors and symbol of config.toml.
-- In those two it appears only while transcribing, for the animation: their own
-- badge cannot move smoothly.

local M = {}

local WIDTH, HEIGHT, MARGIN = 88, 30, 12
local TEXT_TOP = 7

-- While transcribing, the characters of the symbol hop one after the other (times in seconds).
local WAVE = { fps = 30, period = 1.1, hop = 0.5, delay = 0.16, height = 6, spacing = 12 }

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
local waveTimer = nil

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

local function pill(color)
  return {
    type = "rectangle",
    action = "fill",
    fillColor = { hex = color },
    roundedRectRadii = { xRadius = HEIGHT / 2, yRadius = HEIGHT / 2 },
  }
end

local function label(text, color, frame)
  return {
    type = "text",
    text = text,
    textFont = "Menlo-Bold",
    textSize = 13,
    textAlignment = "center",
    textColor = { hex = color },
    frame = frame,
  }
end

-- How far up the character at this position is after so many seconds.
local function lift(seconds, position)
  local phase = (seconds - (position - 1) * WAVE.delay) % WAVE.period
  return phase < WAVE.hop and WAVE.height * math.sin(math.pi * phase / WAVE.hop) or 0
end

local function startWave(ui)
  local chars = {}
  for _, code in utf8.codes(ui.transcribing_icon) do
    chars[#chars + 1] = utf8.char(code)
  end
  local spacing = math.min(WAVE.spacing, (WIDTH - HEIGHT) / math.max(1, #chars))
  local function frame(position, seconds)
    local center = WIDTH / 2 + (position - (#chars + 1) / 2) * spacing
    return { x = center - 15, y = TEXT_TOP - lift(seconds, position), w = 30, h = HEIGHT }
  end

  local elements = { pill(ui.transcribing_bg) }
  for i, char in ipairs(chars) do
    elements[i + 1] = label(char, ui.transcribing_fg, frame(i, 0))
  end
  canvas:replaceElements(elements)

  local started = hs.timer.secondsSinceEpoch()
  waveTimer = hs.timer.doEvery(1 / WAVE.fps, function()
    local seconds = hs.timer.secondsSinceEpoch() - started
    for i = 1, #chars do
      canvas[i + 1].frame = frame(i, seconds)
    end
  end)
end

local function draw(status)
  if not canvas then
    -- Screen with the focused window, below the menu bar.
    local screen = hs.screen.mainScreen():frame()
    canvas = hs.canvas.new({ x = screen.x + screen.w - WIDTH - MARGIN, y = screen.y + MARGIN, w = WIDTH, h = HEIGHT })
    canvas:level("overlay")
    canvas:behavior({ "canJoinAllSpaces", "stationary", "fullScreenAuxiliary" })
  end
  if status.state == "recording" then
    local seconds = math.max(0, math.floor(hs.timer.secondsSinceEpoch() - status.state_since))
    local text = string.format("● %02d:%02d", seconds // 60, seconds % 60)
    canvas:replaceElements({
      pill(status.ui.recording_bg),
      label(text, status.ui.recording_fg, { x = 0, y = TEXT_TOP, w = WIDTH, h = HEIGHT - TEXT_TOP }),
    })
  elseif not waveTimer then
    startWave(status.ui)
  end
  canvas:show()
end

function M.stop()
  if timer then
    timer:stop()
    timer = nil
  end
  if waveTimer then
    waveTimer:stop()
    waveTimer = nil
  end
  if canvas then
    canvas:delete()
    canvas = nil
  end
end

-- Call when a recording starts: follows the daemon state until it is idle again.
function M.start(baseUrl)
  M.stop()
  local hasOwnBadge = focusedInputHasOwnBadge()
  local own
  local function refresh()
    hs.http.asyncGet(baseUrl .. "/status", {}, function(code, body)
      if timer ~= own then
        return -- stopped or restarted while the request was in flight
      end
      local ok, status = pcall(hs.json.decode, body)
      if code ~= 200 or not ok or not status or status.state == "idle" then
        M.stop()
      elseif status.state == "transcribing" or not hasOwnBadge then
        draw(status)
      end
    end)
  end
  own = hs.timer.doEvery(0.5, refresh)
  timer = own
  refresh()
end

return M
