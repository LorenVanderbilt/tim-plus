-- Plays a checkpoint bonus scene the game has but never triggers: the "bonus earned" flag (0x10A8B8) set one
-- second after loading. On Novice past its first checkpoint: the windmill scene; on Expert past its first
-- checkpoint: "MARVEROUS! STRAIGHT ROUTE!! IN ZIGZAG COURSE". (Novice before the checkpoint: the slot machine's.)
-- ./run.sh -- -state SAVE -autoboot_script tools/probes/bonus_scene.lua
local m = manager.machine.devices[":maincpu"].spaces["program"]
local f = 0
emu.register_frame_done(function()
  f = f + 1
  if f == 60 then m:write_u16(0x10A8B8, 1) end
end)
