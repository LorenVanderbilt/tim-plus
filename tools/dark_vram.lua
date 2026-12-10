-- Run by tools/dark_vram.py: on frames where the screen is (nearly) black, logs the VRAM data writes (0x3C0002)
-- made while the picture's lines are drawn (TV lines 16-239), by PC: how many, on how many dark frames, the first and
-- last line. On real hardware such writes can show as dots / static over black (blues-journey-plus's game over,
-- 2026-12-04); MAME shows nothing. MAME 0.289's screen has no vpos(): the line comes from the time to the next vblank.
local cpu = manager.machine.devices[":maincpu"]
local mem = cpu.spaces["program"]
local scr = manager.machine.screens[":screen"]
local stats, frames, this = {}, 0, {}

local function line()
  return math.floor(240 - scr:time_until_vblank_start():as_double() / scr.scan_period)
end

local function write(offset)
  if offset ~= 0x3C0002 then return end
  local l = line()
  if l < 16 or l > 239 then return end
  local pc = cpu.state["PC"].value
  local s = this[pc]
  if not s then s = {n = 0, first = l, last = l}; this[pc] = s end
  s.n = s.n + 1
  if l < s.first then s.first = l end
  if l > s.last then s.last = l end
end

local function dark()
  local px, w, h = scr:pixels()
  if not px or w == 0 then return false end
  local sum, n = 0, 0
  for y = 8, h - 8, 16 do
    for x = 8, w - 8, 16 do
      local i = (y * w + x) * 4
      local b, g, r = px:byte(i + 1), px:byte(i + 2), px:byte(i + 3)
      sum = sum + r + g + b; n = n + 1
    end
  end
  return sum / (3 * n) < 24
end

SUB = emu.add_machine_frame_notifier(function()
  frames = frames + 1
  if frames == 2 then
    WTAP = mem:install_write_tap(0x3C0000, 0x3C0003, "dark_vram", function(o) pcall(write, o) end)
  end
  if frames > 2 then
    local ok, d = pcall(dark)
    if ok and d then
      for pc, s in pairs(this) do
        local t = stats[pc]
        if not t then t = {n = 0, frames = 0, first = s.first, last = s.last, at = frames}; stats[pc] = t end
        t.n = t.n + s.n; t.frames = t.frames + 1
        if s.first < t.first then t.first = s.first end
        if s.last > t.last then t.last = s.last end
      end
    end
  end
  this = {}
end)

STOP = emu.add_machine_stop_notifier(function()
  local f = io.open(os.getenv("DARK_VRAM_OUT"), "w")
  for pc, s in pairs(stats) do f:write(string.format("%06X %d %d %d %d %d\n", pc, s.n, s.frames, s.first, s.last, s.at)) end
  f:close()
end)
