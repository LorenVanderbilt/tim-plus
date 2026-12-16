-- Shows the restored secret-1UP spots (patch 340: Novice's triple windmill, Expert's zigzag gates) - MAME only, the
-- game itself doesn't draw them (Expert's gates: a pink line = the height a gate noted; all within 12 px of gate
-- 1's pays). Yellow = spots / gates not touched yet, green = touched; blue = START (clears the spots), white =
-- CHECK (all six touched: the bonus). A box shows where the Zap-Rod's ring has to be. The small cross = the ring's
-- middle as the game sees it. "1UP EARNED" once the bonus is had (until the course starts again).
--   ./run.sh -- -state new_21 -autoboot_script tools/probes/bonus_spots.lua   (Expert: -state new_32)
local m = manager.machine.devices[":maincpu"].spaces["program"]
local s = manager.machine.screens[":screen"]

local function box(x0, y0, x1, y1, col)
  s:draw_box(x0, y0, x1, y1, col, 0)
  s:draw_box(x0 + 1, y0 + 1, x1 - 1, y1 - 1, col, 0)
end

-- A save made before the spots existed holds the old area list until the next try: put the new one in now (the
-- lists patch 340's hook at 0x1C1A8 picks - found from its "lea ...(pc),a0": Novice's first, then Expert's).
local lists = {}
if m:read_u16(0x1C1A8) == 0x4EB9 then
  local h = m:read_u32(0x1C1AA)
  for a = h, h + 80, 2 do
    if m:read_u16(a) == 0x41FA and #lists < 2 then lists[#lists + 1] = a + 2 + m:read_i16(a + 2) end
  end
end
local function refresh()
  local list = lists[m:read_u16(0x108086)]       -- course 1 = Novice, 2 = Expert
  if not list then return end
  local a, n = 0x10A364, 0
  while m:read_i16(a) >= 0 do n = n + 1; a = a + 16 end
  local b, k = list, 0
  while m:read_i16(b) >= 0 do k = k + 1; b = b + 16 end
  if n == k then return end
  for i = 0, k * 16 + 1, 2 do m:write_u16(0x10A364 + i, m:read_u16(list + i)) end
  print("bonus_spots: the spots put in the area list")
end

local started = false
emu.register_frame_done(function()
  if not started then
    started = true
    if m:read_u8(0x10EF05) ~= 0 then        -- a save made invincible (a test probe's): the cages don't carry the rod
      m:write_u8(0x10EF05, 0)
      print("bonus_spots: invincibility switched off")
    end
    if m:read_u8(0x10ED10) == 1 then print("bonus_spots: a TIME TRIAL run - no bonus scene or 1UP in it") end
  end
  refresh()
  local cx, cy = m:read_i16(0x10215C), m:read_i16(0x10215E)
  local a = 0x10A364
  while m:read_i16(a) >= 0 do
    local code = m:read_u16(a + 14) & 0x3FFF
    local base = (code >= 0x70 and code <= 0x7E) and 0x70 or ((code >= 0x60 and code <= 0x6E) and 0x60 or nil)
    if base then
      local ax, ay, w, h = m:read_i16(a + 2), m:read_i16(a + 4), m:read_i16(a + 6), m:read_i16(a + 8)
      -- ring-centred area: x from ax - 10 to ax + w + 12, y from ay - 26 to ay + h - 4
      local x0, x1 = ax - 10 - cx, ax + w + 12 - cx
      local y0, y1 = ay - 26 - cy, ay + h - 4 - cy
      local col, mark = 0xffffff00, nil
      if code == base then col = 0xff3080ff
      elseif code == base + 14 then col = 0xffffffff
      else
        local v = m:read_i16(0x10A8BC + (code - base - 2))
        if base == 0x70 and v ~= 0 then col = 0xff00ff40 end
        if base == 0x60 and v > 200 then col = 0xff00ff40; mark = v - 4 - cy end   -- a gate's noted height
      end
      if x1 > 0 and x0 < 320 and y1 > 0 and y0 < 224 then
        box(math.max(x0, 0), math.max(y0, 0), math.min(x1, 319), math.min(y1, 223), col)
        if mark and mark >= 0 and mark < 224 then s:draw_line(math.max(x0 - 4, 0), mark, math.min(x1 + 4, 319), mark, 0xffff40ff) end
      end
    end
    a = a + 16
  end
  local rx, ry = m:read_i16(0x108EA6) + 12 - cx, m:read_i16(0x108EAA) - 4 - cy
  s:draw_line(rx - 3, ry, rx + 3, ry, 0xffff40ff)
  s:draw_line(rx, ry - 3, rx, ry + 3, 0xffff40ff)
  if m:read_u16(0x108086) == 2 then                  -- Expert: how far the noted heights are from gate 1's
    local g1, worst, n = m:read_i16(0x10A8BC), 0, 0
    for j = 0, 5 do
      local v = m:read_i16(0x10A8BC + 2 * j)
      if v > 200 then n = n + 1; worst = math.max(worst, math.abs(v - g1)) end
    end
    if n > 0 then s:draw_text(8, 30, string.format("GATES %d/6  OFF BY %d PX (12 OK)", n, worst), worst <= 12 and 0xff00ff40 or 0xffff4040) end
  end
  local got = m:read_u8(0x10A8BA)
  if m:read_u8(0x10ED10) == 1 then s:draw_text(120, 40, "TIME TRIAL: NO BONUS", 0xffff4040) end
  if m:read_u16(0x108086) == 1 and (got & 2) ~= 0 then s:draw_text(120, 30, "1UP EARNED", 0xff00ff40) end
  if m:read_u16(0x108086) == 2 and (got & 1) ~= 0 then s:draw_text(120, 30, "1UP EARNED", 0xff00ff40) end
end)
