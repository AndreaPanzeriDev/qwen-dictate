-- Qwen Dictate integration for Hammerspoon (macOS).
-- Handles the global hotkey, menu bar indicator and delivering the text to the
-- input where the dictation started (OpenCode / Claude Code TUIs show their own
-- inline status too).

local M = {}
local overlay = nil -- on-screen badge, loaded by M.bind()

M.baseUrl = os.getenv("QWEN_DICTATE_URL") or "http://127.0.0.1:8765"
M.menubarEnabled = true

local ITERM = "com.googlecode.iterm2"
-- Claude Code folds a single paste of more than 800 characters into a
-- "[Pasted text]" chip: deliver longer text as several smaller pastes.
local MAX_PART = 500

local inFlight = false
local menubar = nil
local pollTimer = nil
local pasteTimer = nil
local lastResultId = 0

local function setMenubar(symbol)
  if overlay then
    if symbol then
      overlay.start(M.baseUrl)
    else
      overlay.stop()
    end
  end
  if not M.menubarEnabled then
    return
  end
  if symbol == nil then
    if menubar then
      menubar:removeFromMenuBar()
    end
    return
  end
  if not menubar then
    menubar = hs.menubar.new()
    if menubar then
      menubar:setTooltip("Qwen Dictate")
    end
  end
  if menubar then
    menubar:returnToMenuBar()
    menubar:setTitle(symbol)
    menubar:setMenu({
      { title = "Cancel dictation", fn = function()
        hs.http.asyncPost(M.baseUrl .. "/cancel", "", {}, function() end)
        setMenubar(nil)
      end },
    })
  end
end

-- Where the user is typing right now: the app and, for iTerm2, the exact session.
-- iTerm2 exposes the same id to the processes in the session (ITERM_SESSION_ID),
-- so each Claude Code / OpenCode can tell whether the dictation is its own.
local function focusedTarget()
  local app = hs.application.frontmostApplication()
  local bundleId = app and app:bundleID()
  if not bundleId then
    return nil
  end
  local target = { app = bundleId }
  if bundleId == ITERM then
    local ok, id = hs.osascript.applescript(
      'tell application id "' .. ITERM .. '" to id of current session of current window'
    )
    if ok and type(id) == "string" then
      target.session = id
    end
  end
  return target
end

-- Split at spaces (or between UTF-8 characters when there are none).
local function splitText(text)
  local parts = {}
  while #text > MAX_PART do
    local cut = text:sub(1, MAX_PART):match("^.+() ")
    if not cut then
      cut = MAX_PART + 1
      while (text:byte(cut) & 0xC0) == 0x80 do
        cut = cut - 1
      end
    end
    parts[#parts + 1] = text:sub(1, cut - 1)
    text = text:sub(cut)
  end
  parts[#parts + 1] = text
  return parts
end

-- Write into one iTerm2 session, focused or not, without using the clipboard.
local function sendToIterm(session, text)
  local parts = splitText(text)
  local writes = {}
  for i, part in ipairs(parts) do
    local quoted = '"' .. part:gsub('[\\"]', "\\%0") .. '"'
    if #parts > 1 then
      -- Bracketed paste markers keep the parts separate even if the app reads them together.
      quoted = 'escChar & "[200~" & ' .. quoted .. ' & escChar & "[201~"'
    end
    writes[i] = "tell s to write text (" .. quoted .. ") newline no"
  end
  local ok, sent = hs.osascript.applescript(string.format([[
set escChar to character id 27
tell application id "%s"
  repeat with w in windows
    repeat with t in tabs of w
      repeat with s in sessions of t
        if id of s is "%s" then
          %s
          return true
        end if
      end repeat
    end repeat
  end repeat
end tell
return false]], ITERM, session, table.concat(writes, "\n          ")))
  return ok and sent == true
end

-- Paste into whatever has the focus, then restore the previous clipboard.
local function pasteIntoFocused(text)
  local previous = hs.pasteboard.getContents()
  local parts = splitText(text)
  local index = 0
  local function pasteNext()
    index = index + 1
    if index <= #parts then
      hs.pasteboard.setContents(parts[index])
      pasteTimer = hs.timer.doAfter(0.12, function()
        hs.eventtap.keyStroke({ "cmd" }, "v", 0)
        pasteTimer = hs.timer.doAfter(0.2, pasteNext)
      end)
    else
      pasteTimer = hs.timer.doAfter(1.8, function()
        if hs.pasteboard.getContents() == parts[#parts] and previous ~= nil then
          hs.pasteboard.setContents(previous)
        end
      end)
    end
  end
  pasteNext()
end

-- Results arrive from /toggle or from polling: resultId makes sure each is delivered once.
local function deliver(resultId, text, target)
  if type(resultId) ~= "number" or resultId <= lastResultId then
    return
  end
  lastResultId = resultId
  if type(text) ~= "string" or text == "" then
    return
  end
  if type(target) == "table" and target.session then
    if not sendToIterm(target.session, text) then
      hs.pasteboard.setContents(text)
      hs.alert.show("Qwen Dictate: the original session is not available, text copied to the clipboard")
    end
  else
    pasteIntoFocused(text)
  end
end

local function stopPolling()
  if pollTimer then
    pollTimer:stop()
    pollTimer = nil
  end
end

local function startPolling()
  stopPolling()
  pollTimer = hs.timer.doEvery(1.0, function()
    hs.http.asyncGet(M.baseUrl .. "/status", {}, function(status, body)
      if status == 200 then
        local ok, data = pcall(hs.json.decode, body)
        if ok and data and data.state == "idle" then
          stopPolling()
          setMenubar(nil)
          -- Covers dictations that no /toggle response will deliver: automatic stop
          -- at max_seconds, or a transcription longer than the HTTP timeout.
          deliver(data.result_id, data.last_text, data.result_target)
        end
      end
    end)
  end)
end

function M.toggle()
  if inFlight then
    return
  end
  inFlight = true
  -- The daemon keeps the target of the hotkey press that starts the recording.
  local payload = hs.json.encode({ inject = false, feedback = false, target = focusedTarget() })
  local headers = { ["Content-Type"] = "application/json" }
  hs.http.asyncPost(M.baseUrl .. "/toggle", payload, headers, function(status, body)
    inFlight = false
    if status ~= 200 then
      if not pollTimer then
        hs.sound.getByName("Basso"):play()
        if status < 0 then -- no HTTP response at all
          hs.alert.show("Qwen Dictate: the daemon is not responding")
        end
      end
      return
    end
    local ok, data = pcall(hs.json.decode, body)
    if not ok or not data then
      return
    end

    local state = data.state
    if state == "recording" then
      -- Start sound is played by the daemon according to config.toml [sounds].
      lastResultId = data.result_id or 0
      setMenubar("🎙️")
      startPolling()
    elseif state == "done" then
      stopPolling()
      setMenubar(nil)
      deliver(data.result_id, data.text, data.target)
    elseif state == "empty" or state == "error" or state == "busy" or state == "loading" then
      setMenubar(nil)
    end
  end)
end

function M.bind(mods, key)
  overlay = require("qwen-dictate-overlay")
  hs.hotkey.bind(mods, key, function()
    M.toggle()
  end)
end

return M
