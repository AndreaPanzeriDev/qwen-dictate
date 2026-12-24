-- Qwen Dictate integration for Hammerspoon (macOS).
-- Handles the global hotkey, sound cues, menu bar indicator and pasting into the
-- focused input (OpenCode / Claude Code TUIs show their own inline status too).

local M = {}
local overlay = nil -- on-screen badge, loaded by M.bind()

M.baseUrl = os.getenv("QWEN_DICTATE_URL") or "http://127.0.0.1:8765"
M.menubarEnabled = true

local inFlight = false
local menubar = nil
local prevClipboard = nil
local pollTimer = nil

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
      menubar:returnToMenuBar()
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
    menubar:setTitle(symbol)
    menubar:setMenu({
      { title = "Annulla dettatura", fn = function()
        hs.http.asyncGet(M.baseUrl .. "/cancel", {}, function() end)
        setMenubar(nil)
      end },
    })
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
  hs.http.asyncGet(M.baseUrl .. "/toggle?inject=false&feedback=false", {}, function(status, body)
    inFlight = false
    if status ~= 200 then
      hs.sound.getByName("Basso"):play()
      return
    end
    local ok, data = pcall(hs.json.decode, body)
    if not ok or not data then
      return
    end

    local state = data.state
    if state == "recording" then
      -- Start sound is played by the daemon according to config.toml [sounds].
      setMenubar("🎙️")
      startPolling()
    elseif state == "done" and data.text and data.text ~= "" then
      local text = data.text
      prevClipboard = hs.pasteboard.getContents()
      hs.pasteboard.setContents(text)
      hs.timer.doAfter(0.12, function()
        hs.eventtap.keyStroke({ "cmd" }, "v", 0)
        setMenubar(nil)
        if text:len() <= 750 then
          hs.timer.doAfter(2.0, function()
            if hs.pasteboard.getContents() == text and prevClipboard ~= nil then
              hs.pasteboard.setContents(prevClipboard)
            end
          end)
        end
      end)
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
