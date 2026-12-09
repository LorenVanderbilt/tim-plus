NAME = "name-entry"
DESCRIPTION = "Home console / standard MVS: the initials entry's letters go the way the joystick points"

# The initials entry after a new course record (the course-clear screen's state 8, 0xA7A8; asked once a game, while
# the player's initials 0x108EBA are still 0xFF) turns the trackball's X movement (0x10A7CE) into letter steps:
#   0xA7CE  move.w 0x27CE(a5),d0 ; neg.w d0      then add.w 0x28AC(a5),d0 ... every 16 a letter (0x28AA)
# The neg made rolling the ball right turn the letter wheel the other way - on a joystick, Right went back through
# the alphabet (the user, Analogue Pocket, 2026-12-09). With the Plus on, no neg: Right = the next letter.

from patchlib import jsr

PLUS_OFF = 0x10EC63                     # patch 280's switch: 0 = the Plus on
SITE = 0xA7CE
X_MOVED = 0x10A7CE


def apply(rom):
    code = f"""
    move.w 0x{X_MOVED:X},%d0
    tst.b 0x{PLUS_OFF:X}
    beq.s 1f
    neg.w %d0                           | the cabinet: as before
1:  rts
"""
    base = rom.place_code(code, why="the initials entry: Right = the next letter")
    rom.write(SITE, jsr(base), expect=bytes.fromhex("302D27CE4440"), why="initials entry: X not reversed on the console")
