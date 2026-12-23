-- Qwen Dictate integration for Hammerspoon (macOS).
-- Handles the global hotkey, instant alerts/sounds and pasting into the focused
-- input (e.g. OpenCode or Claude Code running in Terminal/iTerm/Ghostty/VS Code).

local M = {}

M.baseUrl = os.getenv("QWEN_DICTATE_URL") or "http://127.0.0.1:8765"
M.alertDuration = 2.0
M.menubarEnabled = true

local inFlight = false
local menubar = nil
local prevClipboard = nil
local pollTimer = nil

local function setMenubar(symbol)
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
        hs.alert.show("🚫 Dettatura annullata", 1.5)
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
  pollTimer = hs.timer.doEvery(1.5, function()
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
      hs.alert.show("⚠️ Qwen Dictate non raggiungibile (il daemon è attivo?)", 3)
      return
    end
    local ok, data = pcall(hs.json.decode, body)
    if not ok or not data then
      hs.alert.show("⚠️ Risposta non valida dal daemon Qwen", 2)
      return
    end

    local state = data.state
    if state == "recording" then
      hs.sound.getByName("Tink"):play()
      setMenubar("🎙️")
      hs.alert.show("🎙️ Dettatura in corso… (premi di nuovo la hotkey per trascrivere)", 3)
      startPolling()
    elseif state == "done" and data.text and data.text ~= "" then
      local text = data.text
      prevClipboard = hs.pasteboard.getContents()
      hs.pasteboard.setContents(text)
      hs.timer.doAfter(0.12, function()
        hs.eventtap.keyStroke({ "cmd" }, "v", 0)
        setMenubar(nil)
        hs.sound.getByName("Glass"):play()
        hs.alert.show("✅ " .. (text:sub(1, 70) .. (text:len() > 70 and "…" or "")), M.alertDuration)
        hs.timer.doAfter(2.0, function()
          if hs.pasteboard.getContents() == text and prevClipboard ~= nil then
            hs.pasteboard.setContents(prevClipboard)
          end
        end)
      end)
    elseif state == "empty" then
      setMenubar(nil)
      hs.alert.show("🔇 Nessun parlato rilevato", 2)
    elseif state == "loading" then
      hs.alert.show("⏳ Modello Qwen in caricamento, riprova tra qualche secondo…", 3)
    elseif state == "busy" then
      hs.alert.show("⏳ Trascrizione già in corso…", 2)
    else
      setMenubar(nil)
      local msg = data.message or "Errore sconosciuto"
      hs.sound.getByName("Basso"):play()
      hs.alert.show("⚠️ " .. msg, 4)
    end
  end)
end

function M.bind(mods, key)
  hs.hotkey.bind(mods, key, function()
    M.toggle()
  end)
end

return M
