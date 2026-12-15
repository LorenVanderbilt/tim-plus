-- Shows the restored secret-1UP spots (patch 340: Novice's triple windmill) - MAME only, the game itself doesn't
-- draw them. Yellow squares = spots not touched yet, green = touched; blue = START (clears the spots), white =
-- CHECK (all six touched: the bonus). A box shows where the Zap-Rod's ring has to be. The small cross = the ring's
-- middle as the game sees it. "1UP EARNED" once the bonus is had (until the course starts again).
--   ./run.sh -- -state new_21 -autoboot_script tools/probes/bonus_spots.lua
local m = manager.machine.devices[":maincpu"].spaces["program"]
local s = manager.machine.screens[":screen"]

local function box(x0, y0, x1, y1, col)
  s:draw_box(x0, y0, x1, y1, col, 0)
  s:draw_box(x0 + 1, y0 + 1, x1 - 1, y1 - 1, col, 0)
end

-- A save made before the spots existed holds the old area list until the next try: put the new one in now (the
-- list patch 340's hook at 0x1C1A8 picks for Novice - found from its "lea wm_areas(pc),a0").
local function new_list()
  local h = m:read_u32(0x1C1AA)
  if m:read_u16(0x1C1A8) ~= 0x4EB9 then return nil end
  for a = h, h + 60, 2 do
    if m:read_u16(a) == 0x41FA then
      local d = m:read_i16(a + 2)
      return a + 2 + d
    end
  end
end
local list = new_list()
local function refresh()
  if not list or m:read_u16(0x108086) ~= 1 then return end
  local a, n = 0x10A364, 0
  while m:read_i16(a) >= 0 do n = n + 1; a = a + 16 end
  local b, k = list, 0
  while m:read_i16(b) >= 0 do k = k + 1; b = b + 16 end
  if n == k then return end
  for i = 0, k * 16 + 1, 2 do m:write_u16(0x10A364 + i, m:read_u16(list + i)) end
  print("bonus_spots: the windmill spots put in the area list")
end

emu.register_frame_done(function()
  refresh()
  local cx, cy = m:read_i16(0x10215C), m:read_i16(0x10215E)
  local a = 0x10A364
  while m:read_i16(a) >= 0 do
    local code = m:read_u16(a + 14) & 0x3FFF
    if code >= 0x70 and code <= 0x7E then
      local ax, ay, w, h = m:read_i16(a + 2), m:read_i16(a + 4), m:read_i16(a + 6), m:read_i16(a + 8)
      -- ring-centred area: x from ax - 10 to ax + w + 12, y from ay - 26 to ay + h - 4
      local x0, x1 = ax - 10 - cx, ax + w + 12 - cx
      local y0, y1 = ay - 26 - cy, ay + h - 4 - cy
      local col = 0xffffff00
      if code == 0x70 then col = 0xff3080ff
      elseif code == 0x7E then col = 0xffffffff
      elseif m:read_u16(0x10A8BC + (code - 0x72)) ~= 0 then col = 0xff00ff40 end
      if x1 > 0 and x0 < 320 and y1 > 0 and y0 < 224 then
        box(math.max(x0, 0), math.max(y0, 0), math.min(x1, 319), math.min(y1, 223), col)
      end
    end
    a = a + 16
  end
  local rx, ry = m:read_i16(0x108EA6) + 12 - cx, m:read_i16(0x108EAA) - 4 - cy
  s:draw_line(rx - 3, ry, rx + 3, ry, 0xffff40ff)
  s:draw_line(rx, ry - 3, rx, ry + 3, 0xffff40ff)
  if (m:read_u8(0x10A8BA) & 2) ~= 0 then s:draw_text(120, 30, "1UP EARNED", 0xff00ff40) end
end)
