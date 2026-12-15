-- Music watch: shows the music the game last started (top-left of the MAME window) and logs every music start,
-- stop and fade to recordings/music_log.txt - for checking each menu / screen plays the right music.
-- The M key's saves (savekey.lua) still work.
--   ./run.sh -- -autoboot_script tools/probes/music_watch.lua
-- How it knows: the game queues its music requests at 0x10E202 (0x243C, list 0x2498: 0x20nn = song nn) and its
-- effects at 0x10E286 (the continue jingle is effect 0x0F33). docs/code_map.md "Music".
dofile("../neogeo-notes/tools/mame/savekey.lua")

local m = manager.machine.devices[":maincpu"].spaces["program"]
local screen = manager.machine.screens[":screen"]
local NAMES = {
  [0x2E] = "01 TITLE", [0x2B] = "02 RANK", [0x28] = "03 SELECT", [0x29] = "04 TOUR", [0x26] = "05 PRACTICE",
  [0x21] = "06 NOVICE", [0x23] = "07 EXPERT", [0x24] = "08 PROFESSIONAL", [0x25] = "09 PRO LAST STRETCH",
  [0x22] = "10 HURRY UP", [0x30] = "11 GOAL", [0x31] = "12 PRO GOAL", [0x2C] = "13 MISS", [0x27] = "14 GAME OVER",
  [0x2D] = "15 STAFF ROLL", [0x2F] = "16 PRO PENULTIMATE", [0x34] = "17 THE END", [0x2A] = "(silence)",
}
local OTHER = { [0x0020] = "stop", [0x000F] = "stop (0F)", [0x0004] = "sound off", [0x0003] = "cmd 03",
                [0x0007] = "cmd 07", [0x007F] = "cmd 7F" }
local now, frame, start = "-", 0, os.time()
local log = io.open("recordings/music_log.txt", "w")

local function note(text)
  local secs = frame // 60
  local line = string.format("%3d:%02d  step %3d  %s", secs // 60, secs % 60, m:read_u16(0x10806C), text)
  log:write(line, "\n") log:flush()
  print(line)
end

local function what(word)
  if word & 0xFF00 == 0x2000 then return "music " .. (NAMES[word & 0xFF] or string.format("song %02X", word & 0xFF)) end
  if word & 0xFF00 == 0x0A00 then return "fade out" end
  return OTHER[word] or string.format("cmd %04X", word)
end

MUSIC_TAP = m:install_write_tap(0x10E206, 0x10E285, "music_watch", function(offset, data, mask)
  local w = what(data)
  if data & 0xFF00 == 0x2000 then now = w:sub(7) elseif data == 0x0020 or data == 0x000F then now = "(stopped)" end
  note(w)
end)
EFFECT_TAP = m:install_write_tap(0x10E28A, 0x10E309, "music_watch_fx", function(offset, data, mask)
  if data == 0x0F33 then now = "CONTINUE JINGLE (sfx 34)" note("effect: continue jingle") end
end)

emu.register_frame_done(function()
  frame = frame + 1
  screen:draw_box(0, 0, 150, 10, 0xC0000000, 0xC0000000)
  screen:draw_text(2, 1, "MUSIC: " .. now, 0xFFFFFF00)
end)
