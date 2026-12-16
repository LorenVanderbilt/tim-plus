NAME = "screen-changes"
DESCRIPTION = ("Home console / standard MVS: cleaner screen changes on real hardware - the fades' covers written "
               "before or faster into the picture, no early blue / 'plus' leaving the options, no broken-up figure "
               "when the intro is skipped")

# Three of the game's fades cover the whole fix layer with a dither tile (0xBC08-0E / 0xCC08-0E) each frame: 0x3A90
# (the screen change's fade, 0x108074 - in the vblank interrupt, after its other work) and 0x1610C / 0x1619E (the
# ending's fades, used by patch 080's power-on intro - so also when the intro is skipped and on the way back to the
# title; run by the main loop just after the vblank). 1216 tiles take ~30 TV lines and started near line 0, so about
# half was written while the TV drew the picture's top (MAME's lines 16-31) - on the user's Analogue Pocket that
# showed as static at the top of the screen as screens changed (2026-12-09). MAME shows nothing. VRAM written while a
# line is drawn disturbs that line whatever part of VRAM it goes to (../neogeo-notes/findings.md: dots over black),
# so the fix is the time, not the order.
# With the Plus on, both kinds are written at the start of the vblank interrupt, just after its colour upload
# (from ~line -13 to ~13, before the picture starts at line 16):
#   - the main loop's fills (0x1610C / 0x1619E) are saved and written there in the next vblank (nothing writes the
#     fix layer between them and that vblank - checked in every recorded test); the BETA mark, drawn later in that
#     vblank, is left out on those frames, as the fill used to cover it;
# Fix rows 0-1 and 30-31 (off the picture) are no longer filled, to save time.
#   - the screen change's fill is written there in the same vblank with the tile 0x3A56 is about to choose, and
#     skipped at 0x3A90 when its tile matches (nothing writes the fix layer before it in the vblank - checked).
# The cabinet's game keeps its own loops.

import patchlib
from patchlib import jsr

PLUS_OFF = 0x10EC63                     # patch 280's switch: 0 = the Plus on
COLUMNS = 38
FADE = 0x108074                         # the screen change's fade counter (0 = none)
FADE_TILES = 0x3AB0                     # its 8 tiles (the game's table)
PEND = 0x10ED00                         # (spare RAM) a main-loop fill waiting: tile (0 = none), start, rows
EARLY = 0x10ED06                        # the screen change's tile already written this vblank (0 = none)
COVERED = 0x10ED08                      # a main-loop fill written this vblank: no BETA mark over it (as before)
HOOK_FIX = 0x132E                       # the vblank's fix work: patch 210's scripts + BETA mark (jsr there)
SITE_A, SITE_B, SITE_C = 0x3A90, 0x1610C, 0x1619E
HOOK_VBL = 0x1364                       # the vblank's call after its colour upload (patch 030's jmp there)
HOOK_END = 0x133A                       # the vblank's end, also reached when it skips its work (screen loading)


def apply(rom):
    nxt = int.from_bytes(rom.data[HOOK_VBL + 2:HOOK_VBL + 6], "big")
    fix = int.from_bytes(rom.data[HOOK_FIX + 2:HOOK_FIX + 6], "big")          # patch 210's: jsr 0x1F32; bsr.w (a later
    assert rom.data[fix:fix + 6] == bytes.fromhex("4EB81F326100")           # patch's work); then the BETA mark
    fix_next = fix + 6 + int.from_bytes(rom.data[fix + 6:fix + 8], "big", signed=True)
    code = f"""
    bra.w fill_a                        | +0  0x3A90  (d0 tile; 1216 tiles from 0x7020)
    bra.w fill_b                        | +4  0x1610C (d0 tile, d1 start, d3 rows - 1)
    bra.w fill_c                        | +8  0x1619E (d0 tile, d2 start, d3 rows - 1)
    bra.w vbl                           | +12 the vblank, after its colours
    bra.w vbl_end                       | +16 the vblank's end
    bra.w fixwork                       | +20 the vblank's fix work

| In the original a main-loop fill came after the vblank's fix work and covered the BETA mark; now it comes before.
fixwork:
    tst.b 0x{COVERED:X}
    bne.s 1f
    jmp 0x{fix:X}
1:  jsr 0x1F32                          | the fix scripts, and the patch's next work - no BETA mark this frame
    jmp 0x{fix_next:X}

| rows: a0 = 0x3C0002, d0 tile, d4 start address, d5 rows (each COLUMNS tiles, a column apart); keeps all but d4 / d5
| Rows 0-1 and 30-31 are skipped: off the picture (lines 0-15, 240-255), and it saves ~4 TV lines.
rows:
    movem.l %d1/%d6,-(%sp)
    move.w #32,2(%a0)                   | next column
    subq.w #1,%d5
1:  move.w %d4,%d6
    andi.w #31,%d6
    subq.w #2,%d6
    cmpi.w #27,%d6
    bhi.s 3f                            | not rows 2-29
    move.w %d4,-2(%a0)
    moveq #{COLUMNS - 1},%d6
2:  move.w %d0,(%a0)
    dbf %d6,2b
3:  addq.w #1,%d4                       | the next row
    dbf %d5,1b
    move.w #1,2(%a0)                    | (the game's loops leave it at 1)
    movem.l (%sp)+,%d1/%d6
    rts

| a waiting main-loop fill, written now (a0 = 0x3C0002); keeps all but d0 / d4 / d5
pending:
    move.w 0x{PEND:X},%d0
    beq.s 9f
    clr.w 0x{PEND:X}
    st 0x{COVERED:X}
    move.w 0x{PEND + 2:X},%d4
    move.w 0x{PEND + 4:X},%d5
    bra.w rows
9:  rts

vbl:
    tst.b 0x{PLUS_OFF:X}
    bne.s 9f
    movem.l %d0-%d2/%d4-%d5/%a0,-(%sp)
    lea 0x3C0002,%a0
    clr.b 0x{COVERED:X}
    bsr.w pending
    clr.w 0x{EARLY:X}
    move.w 0x{FADE:X},%d0               | the screen change's fade: its tile as 0x3A56 will choose it
    beq.s 8f
    moveq #0,%d1
    tst.w %d0
    bpl.s 1f
    neg.w %d0
    moveq #1,%d1
1:  subq.w #1,%d0
    lsr.w #1,%d0
    cmpi.w #7,%d0
    ble.s 2f
    moveq #7,%d0
2:  tst.w %d1
    beq.s 3f
    neg.w %d0
    addq.w #7,%d0
3:  add.w %d0,%d0
    lea 0x{FADE_TILES:X},%a0
    move.w (%a0,%d0.w),%d0
    move.w %d0,0x{EARLY:X}
    lea 0x3C0002,%a0
    move.w #0x7020,%d4
    moveq #32,%d5
    bsr.w rows
8:  movem.l (%sp)+,%d0-%d2/%d4-%d5/%a0
9:  jmp 0x{nxt:X}

vbl_end:                                | the vblank skipped its work: a waiting fill still goes in the gap
    tst.b 0x{PLUS_OFF:X}
    bne.s 9f
    tst.w 0x{PEND:X}
    beq.s 9f
    movem.l %d0/%d4-%d5/%a0,-(%sp)
    lea 0x3C0002,%a0
    bsr.w pending
    movem.l (%sp)+,%d0/%d4-%d5/%a0
9:  bclr #7,0x104B6F                    | (the instruction this replaces)
    rts

| a main-loop fill (a0 = 0x3C0002, d0 tile, d4 start, d5 rows): written now, a row at a time at the hardware's
| quickest safe pace (a write every 12 cycles - the NeoGeoDev wiki's minimum; the game's loop takes 18). Not kept
| for later: the game sets up the next screen in the same frame, and a cover a frame late showed it (the Pocket,
| 2026-12-09). Keeps all but d4 / d5.
now:
    movem.l %d0/%d4-%d5,-(%sp)
    bsr.w pending                       | (one already waiting is written first)
    movem.l (%sp)+,%d0/%d4-%d5
    move.l %d6,-(%sp)
    move.w #32,2(%a0)                   | next column
    subq.w #1,%d5
1:  move.w %d4,%d6
    andi.w #31,%d6
    subq.w #2,%d6
    cmpi.w #27,%d6
    bhi.w 3f                            | not rows 2-29
    move.w %d4,-2(%a0)
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
    nop
    move.w %d0,(%a0)
3:  addq.w #1,%d4
    dbf %d5,1b
    move.w #1,2(%a0)
    move.l (%sp)+,%d6
    rts

fill_a:
    lea 0x3C0002,%a0
    tst.b 0x{PLUS_OFF:X}
    bne.s 8f
    cmp.w 0x{EARLY:X},%d0
    bne.s 1f
    clr.w 0x{EARLY:X}                   | written at the vblank's start already
    moveq #-1,%d1
    rts
1:  movem.l %d4/%d5,-(%sp)              | (the tile changed since: as before, a row at a time)
    move.w #0x7020,%d4
    moveq #32,%d5
    bsr.w rows
    movem.l (%sp)+,%d4/%d5
    moveq #-1,%d1
    rts
8:  move.w #1,2(%a0)                    | the cabinet: as before
    move.w #0x7020,-2(%a0)
    move.w #1215,%d1
9:  move.w %d0,(%a0)
    dbf %d1,9b
    rts

fill_b:
    lea 0x3C0002,%a0
    move.w #32,%d2
    tst.b 0x{PLUS_OFF:X}
    bne.s 8f
    movem.l %d4/%d5,-(%sp)
    move.w %d1,%d4
    move.w %d3,%d5
    addq.w #1,%d5
    bsr.w now
    movem.l (%sp)+,%d4/%d5
    addi.w #{32 * COLUMNS},%d1          | as the loop leaves them
    moveq #-1,%d6
    moveq #-1,%d7
    rts
8:  move.w #1,2(%a0)                    | the cabinet: as before
    moveq #{COLUMNS - 1},%d7
1:  move.w %d1,-2(%a0)
    move.w %d3,%d6
2:  move.w %d0,(%a0)
    dbf %d6,2b
    add.w %d2,%d1
    dbf %d7,1b
    rts

fill_c:
    lea 0x3C0002,%a0
    move.w #32,%d1
    tst.b 0x{PLUS_OFF:X}
    bne.s 8f
    movem.l %d4/%d5,-(%sp)
    move.w %d2,%d4
    move.w %d3,%d5
    addq.w #1,%d5
    bsr.w now
    movem.l (%sp)+,%d4/%d5
    addi.w #{32 * COLUMNS},%d2
    moveq #-1,%d6
    moveq #-1,%d7
    rts
8:  move.w #1,2(%a0)                    | the cabinet: as before
    moveq #{COLUMNS - 1},%d7
1:  move.w %d2,-2(%a0)
    move.w %d3,%d6
2:  move.w %d0,(%a0)
    dbf %d6,2b
    add.w %d1,%d2
    dbf %d7,1b
    rts
"""
    base = rom.place_code(code, why="the fades' fix fills in the gap between pictures")
    # 0x3A90: lea; move.w #1,2(a0); move.w #0x7020,-2(a0); move.w #1215,d1; loop; -> bra 0x3BB4 at 0x3AAC
    rom.write(SITE_A, jsr(base) + bytes.fromhex("6014"),
              expect=bytes.fromhex("41F9003C0002317C"), why="screen change fade: fill at the vblank's start")
    # 0x1610C: lea; move.w #1,2(a0); move.w #32,d2; moveq #37,d7; loop; rts at 0x16130
    rom.write(SITE_B, jsr(base + 4) + bytes.fromhex("4E75"),
              expect=bytes.fromhex("41F9003C0002317C"), why="ending fade: fill in the next vblank")
    # 0x1619E: lea; move.w #32,d1; move.w #1,2(a0); move.w #37,d7; loop; then 0x161C4 (pop d0, subq, rts)
    rom.write(SITE_C, jsr(base + 8) + bytes.fromhex("601E"),
              expect=bytes.fromhex("41F9003C0002323C"), why="ending fade 2: fill in the next vblank")
    rom.write(HOOK_VBL + 2, (base + 12).to_bytes(4, "big"), expect=nxt.to_bytes(4, "big"),
              why="the vblank after its colours: the fades' fills")
    rom.write(HOOK_END, jsr(base + 16), expect=bytes.fromhex("08AD0007CB6F"),
              why="the vblank's end: a waiting fade fill")
    rom.write(HOOK_FIX + 2, (base + 20).to_bytes(4, "big"), expect=fix.to_bytes(4, "big"),
              why="the vblank's fix work: no BETA mark over a fade fill")


    # Leaving the options (patch 170) put the saved backdrop back (patch 020's vblank, PAL_REQ 4) - a bright blue,
    # 0x0008 - and the title's fade-in only takes the backdrop over ~5 frames later: a frame or two of plain blue with
    # the "plus" logo and BETA 1 (the Pocket, 2026-12-09; MAME too). The options go on to the logo / title, which set
    # their own: this exit leaves the backdrop black instead - and clears the logo's pink (palette 184's colour 9),
    # which patch 160's "plus" sign waits for (still there from before, it lit the sign on the black screen). (Patch 250's 2P menu restores it too - kept: it goes
    # back to a title still showing.)
    PAL_REQ = 0x10EF06                  # patch 020's RAM + 6
    BLACK_BD = 0x10ED0A                 # (spare RAM) this exit: a black backdrop
    pat = bytes.fromhex("13FC0004") + PAL_REQ.to_bytes(4, "big") + bytes.fromhex("13FC0002")
    exit_at = rom.data.find(pat, 0, 0x100000)
    assert exit_at > 0 and rom.data.find(pat, exit_at + 1, 0x100000) < 0, "patch 170's options exit not found once"
    put_back = patchlib.find_once(rom, bytes.fromhex("33D100401FFE"), "patch 020's vblank: the saved backdrop put back")
    bd = rom.place_code(f"""
    bra.w ex                            | +0 patch 170's options exit
    tst.b 0x{BLACK_BD:X}                | +4 patch 020's vblank, putting the backdrop back (a1 = the saved one)
    bne.s 1f
    move.w (%a1),0x401FFE
    rts
1:  clr.b 0x{BLACK_BD:X}
    move.w #0x8000,0x401FFE             | black: the title's fade-in brings its own
    clr.w 0x{0x400000 + 184 * 32 + 18:X}            | and patch 160's "plus" waits for the logo's pink again
    rts
ex: st 0x{BLACK_BD:X}
    move.b #4,0x{PAL_REQ:X}
    rts
""", why="leaving the options: a black backdrop, not the saved blue")
    rom.write(exit_at, jsr(bd) + bytes.fromhex("4E71"), expect=pat[:8], why="options exit: black backdrop")
    rom.write(put_back, jsr(bd + 4), expect=bytes.fromhex("33D100401FFE"), why="the backdrop put back: black after the options")

    # Then the title's set-up (0x156E4) wrote its own backdrop (0xB013, a dark blue) mid picture, ~5 frames before
    # its fade-in (0x16062) starts from darker: the same frames showed dark blue. With the Plus on it's left to the
    # fade-in.
    blue = rom.place_code(f"""
    move.w #0xB013,%d0
    tst.b 0x{PLUS_OFF:X}
    beq.s 1f
    move.w %d0,0x401FFE                 | the cabinet: as before
1:  rts
""", why="the title's set-up: its backdrop left to the fade-in")
    rom.write(0x156FC, jsr(blue) + bytes.fromhex("4E714E71"),
              expect=bytes.fromhex("303CB01333C000401FFE"), why="the title's set-up: no backdrop before the fade-in")

    # Skipping the intro: the title's set-up (0x156F0) clears every sprite with the system ROM's routine (0xC004C8),
    # which ran from line 5 to 41 - into the picture: on the Pocket the big figure showed for a frame, broken up
    # (2026-12-09; MAME shows a clean cut). Sent through patch 270's sprites_off (its black_first + 16: every
    # sprite's height 0 first, in a few lines, then the system ROM's clear), as the character select's way in does.
    entry = int.from_bytes(rom.data[0xD5E0 + 2:0xD5E0 + 6], "big")  # patch 270's site 0xD5E0: a bra.w to black_first
    assert rom.data[entry:entry + 2] == bytes.fromhex("6000")
    sprites_off = entry + 2 + int.from_bytes(rom.data[entry + 2:entry + 4], "big", signed=True) + 16
    assert rom.data[sprites_off:sprites_off + 2] == bytes.fromhex("4A39"), "patch 270's sprites_off not found"
    rom.write(0x156F0, jsr(sprites_off), expect=jsr(0xC004C8), why="the title's set-up: sprite heights off first")

    # After a zap (a miss; a practice miss), back to the checkpoint: patch 300's black_first (0x97D4 / 0x980E: the
    # black cover, every sprite's height 0, the system ROM's clear) and then the game's own clear (0x2640-0x267C) ran
    # from line 13 down the screen while the course was still showing - on the Pocket a frame of the old course at
    # the top, a thick band of static and broken-up sprites (the user's photo, 2026-12-09; MAME shows a clean cut).
    # Hiding the sprites (heights 0) wasn't enough: the vblank puts some heights back each frame, and the clearing
    # showed through as blue bars and static (the Pocket, 2026-12-10). With the Plus on, the black cover and then the
    # sprite colours (palettes 16-253, black) are written in the gaps between pictures - the cover and a few in the
    # first, the rest in the next
    # (waited for with interrupts off; the vblank interrupt comes a little late, over black) - and the system ROM's
    # clear and the rest go on behind a black screen. (The game blanks the same palettes itself later, and reloads.)
    MISS_CLEARS = [0x97D4, 0x980E]      # jsr patch 270's black_first: a miss, a practice miss
    targets = {int.from_bytes(rom.data[s + 2:s + 6], "big") for s in MISS_CLEARS}
    assert len(targets) == 1 and all(rom.data[s:s + 2] == bytes.fromhex("4EB9") for s in MISS_CLEARS)
    first = targets.pop()
    assert rom.data[first:first + 2] == bytes.fromhex("6000")
    black_first = first + 2 + int.from_bytes(rom.data[first + 2:first + 4], "big", signed=True)
    # black_first: tst.b PLUS_OFF; bne.w ...; jsr WIPE (the black cover); sprites_off (+16): heights 0, system clear
    assert rom.data[black_first + 10:black_first + 12] == bytes.fromhex("4EB9")
    wipe = int.from_bytes(rom.data[black_first + 12:black_first + 16], "big")
    assert wipe == 0x17D20 and rom.data[wipe:wipe + 2] == bytes.fromhex("4EF9")
    wipe270 = int.from_bytes(rom.data[wipe + 2:wipe + 6], "big")
    # Patch 270's black cover (0x17D20 -> its row-by-row fill) writes a tile every 8 CPU cycles; the video chip
    # needs 12 between writes, and on real hardware the faster ones are dropped: the cover had holes along the right
    # of its rows, and the colours behind showed through as blue bars, then orange ones as the course came back (the
    # Pocket, 2026-12-10; MAME takes every write). With the Plus on, the same cover a tile every 12 cycles - for
    # every screen change that uses it.
    cover = rom.place_code(f"""
    tst.b 0x{PLUS_OFF:X}
    bne.w 9f
    movem.l %d0-%d2/%a0,-(%sp)
    lea 0x3C0002,%a0
    move.w #32,2(%a0)                   | a row at a time from the top
    move.w #0x7000,%d2
    move.w #0xBFD0,%d0
    moveq #31,%d1
1:  move.w %d2,-2(%a0)
    .rept 40
    move.w %d0,(%a0)
    nop                                 | 12 cycles a tile
    .endr
    addq.w #1,%d2
    dbf %d1,1b
    move.w #0xBFC0,0x38(%a5)            | as the original (the bottom line's text tiles)
    movem.l (%sp)+,%d0-%d2/%a0
    rts
9:  jmp 0x{wipe270:X}
""", why="the black cover: a tile every 12 cycles (real hardware drops faster writes)")
    rom.write(wipe + 2, cover.to_bytes(4, "big"), expect=wipe270.to_bytes(4, "big"),
              why="the black cover: 12 cycles a tile (console)")
    dark = rom.place_code(f"""
    tst.b 0x{PLUS_OFF:X}
    bne.w 9f
    movem.l %d0-%d1/%a0,-(%sp)
    move.w %sr,-(%sp)
    ori.w #0x0700,%sr                   | interrupts off
    bsr.s gap                           | the gap after this picture:
    jsr 0x{cover:X}                     |   the black cover,
    lea 0x{0x400000 + 16 * 32:X},%a0
    moveq #47,%d1
    bsr.s blank                         |   palettes 16-63 black
    move.w (%sp),%sr                    | (the vblank's interrupt, late)
    ori.w #0x0700,%sr
1:  move.w 0x3C0006,%d0                 | the next picture...
    lsr.w #7,%d0
    cmpi.w #0x110,%d0
    blo.s 1b
    cmpi.w #0x1F0,%d0
    bhs.s 1b
    bsr.s gap                           | ...and the gap after it: palettes 64-253 black
    move.w #189,%d1
    bsr.s blank
    move.w (%sp)+,%sr
    movem.l (%sp)+,%d0-%d1/%a0
    jmp 0xC004C8                        | then the system ROM's clear (as black_first ends), and the rest, behind black
gap:
    move.w 0x3C0006,%d0
    lsr.w #7,%d0
    cmpi.w #0x1F0,%d0
    blo.s gap
    rts
blank:                                  | d1 + 1 palettes from a0
    moveq #0,%d0
2:  move.l %d0,(%a0)+
    move.l %d0,(%a0)+
    move.l %d0,(%a0)+
    move.l %d0,(%a0)+
    move.l %d0,(%a0)+
    move.l %d0,(%a0)+
    move.l %d0,(%a0)+
    move.l %d0,(%a0)+
    dbf %d1,2b
    rts
9:  jmp 0x{first:X}
""", why="a zap: the black cover and black colours, in two gaps, before the clearing")
    for s in MISS_CLEARS:
        rom.write(s, jsr(dark), expect=jsr(first), why="a miss: sprites off and cover in the gap")

    # The vblank's colour upload (0x1FF0, through patch 120's check) wrote the miss's blanking of palettes 16-253
    # (0x9AD6: 3808 colours, ~52 lines) from line -16 to 36 - colour writes while the picture is drawn: static. With
    # the Plus on, an upload stops before the picture (line 14) and the rest goes in the next vblank, first.
    LEFT = 0x10E380                     # (spare RAM) the rest: a count of entries, then (offset, palettes - 1) each
    LEFT_MAX = 31
    p120 = int.from_bytes(rom.data[0x1FE8 + 2:0x1FE8 + 6], "big")      # 0x1FE8: jmp patch 120's check
    assert rom.data[0x1FE8:0x1FE8 + 2] == bytes.fromhex("4EF9")
    up = rom.place_code(f"""
    tst.b 0x{PLUS_OFF:X}
    bne.w 99f
    move.w 0x3C0006,%d7                 | patch 120's checks: not if the vblank came late, into the picture,
    lsr.w #7,%d7
    cmpi.w #0x110,%d7
    blo.s 0f
    cmpi.w #0x1F0,%d7
    blo.w 98f
0:  tst.w 0x10807A                      | nor while the game holds its colours (a5 + 122)
    bne.w 98f
    movem.l %d0/%d4-%d7/%a0-%a4,-(%sp)
    lea 0x400000,%a3
    lea 0x102AEC,%a0                    | the game's colour buffer (a5 - 21780), laid out as palette RAM
    move.w 0x{LEFT:X},%d7               | last time's rest first
    beq.s 3f
    lea 0x{LEFT + 2:X},%a2
    clr.w 0x{LEFT:X}
    subq.w #1,%d7
    bsr.s run
    bcc.s 3f
    bsr.s keep                          | stopped again: the rest kept, the game's list waits
    bra.s 9f
3:  move.w 0x102AEA,%d7                 | then the game's list (a5 - 21782: its length in bytes)
    beq.s 9f
    clr.w 0x102AEA
    lea 0x1029EA,%a2                    | (a5 - 22038)
    lsr.w #2,%d7
    subq.w #1,%d7
    bsr.s run
    bcc.s 9f
    bsr.s keep
9:  movem.l (%sp)+,%d0/%d4-%d7/%a0-%a4
98: rts
99: jmp 0x{p120:X}

| run: a2 = entries (offset, palettes - 1), d7 = entries - 1. A palette at a time while the TV is outside the
| picture. Carry set if it stopped: d0 / d6 = the entry's rest, a2 / d7 = the entries after it.
run:
1:  move.w (%a2)+,%d0
    move.w (%a2)+,%d6
2:  move.w 0x3C0006,%d5
    lsr.w #7,%d5
    cmpi.w #0x10E,%d5
    blo.s 3f
    cmpi.w #0x1F0,%d5
    blo.s 8f
3:  lea (%a0,%d0.w),%a1
    lea (%a3,%d0.w),%a4
    move.l (%a1)+,(%a4)+
    move.l (%a1)+,(%a4)+
    move.l (%a1)+,(%a4)+
    move.l (%a1)+,(%a4)+
    move.l (%a1)+,(%a4)+
    move.l (%a1)+,(%a4)+
    move.l (%a1)+,(%a4)+
    move.l (%a1)+,(%a4)+
    addi.w #32,%d0
    dbf %d6,2b
    dbf %d7,1b
    andi #0xFE,%ccr                     | done
    rts
8:  ori #1,%ccr
    rts

| keep: the stopped entry's rest and the entries after it into LEFT (from its start - entries are read before
| they're overwritten, as LEFT's own rest only moves down)
keep:
    lea 0x{LEFT + 2:X},%a1
    moveq #0,%d5
1:  cmpi.w #{LEFT_MAX},%d5
    bhs.s 2f                            | (no room: the rest dropped)
    move.w %d0,(%a1)+
    move.w %d6,(%a1)+
    addq.w #1,%d5
    subq.w #1,%d7
    bmi.s 2f
    move.w (%a2)+,%d0
    move.w (%a2)+,%d6
    bra.s 1b
2:  move.w %d5,0x{LEFT:X}
    rts
""", why="the colour upload: what doesn't fit before the picture goes in the next vblank")
    rom.write(0x1FE8 + 2, up.to_bytes(4, "big"), expect=p120.to_bytes(4, "big"),
              why="the colour upload: split at the picture's start")

    # Patch 270's sprites_off (every sprite's height 0 before the system ROM's clear) wrote a height every 8 CPU
    # cycles - under the 12 the video chip needs: real hardware drops some, and those sprites stay up through the
    # clear (the same fault as its black cover, above). With the Plus on, the same a height every 12 cycles - for
    # its two ways in (its entries +20 sprites_off, +32 black_first) and the title's set-up (0x156F0).
    base270 = entry - 32
    def bra_target(at):
        assert rom.data[at:at + 2] == bytes.fromhex("6000")
        return at + 2 + int.from_bytes(rom.data[at + 2:at + 4], "big", signed=True)
    assert bra_target(base270 + 20) == sprites_off and bra_target(base270 + 32) == sprites_off - 16
    heights = rom.place_code(f"""
black_first:                            | +0: the black cover, then the heights
    tst.b 0x{PLUS_OFF:X}
    bne.w 9f
    jsr 0x{wipe:X}                      | (12 cycles a tile too)
sprites_off:                            | +16
    tst.b 0x{PLUS_OFF:X}
    bne.w 9f
    move.l %a0,-(%sp)
    move.w %d0,-(%sp)
    lea 0x3C0002,%a0
    move.w #0x8200,-2(%a0)              | every height 0, 12 cycles a write
    move.w #1,2(%a0)
    moveq #0,%d0
    .rept 512
    move.w %d0,(%a0)
    nop
    .endr
    move.w (%sp)+,%d0
    movea.l (%sp)+,%a0
9:  jmp 0xC004C8
""", why="sprite heights off: 12 cycles a write")
    assert rom.data[heights + 16:heights + 18] == bytes.fromhex("4A39")
    for at, to in ((base270 + 20, heights + 16), (base270 + 32, heights)):
        old = bra_target(at)
        rom.write(at + 2, (to - at - 2).to_bytes(2, "big", signed=True), expect=rom.data[at + 2:at + 4],
                  why="patch 270's sprite heights: 12 cycles a write (console)")
    rom.write(0x156F0, jsr(heights + 16), expect=jsr(sprites_off), why="the title's set-up: heights at 12 cycles")

    # Back to the course select after a course (0x9D76: course step 20), the screen change's fade ends on an empty,
    # black screen; then the select's first state (0x835E) cleared the fix layer and its wallpaper popped up at once,
    # only for its curtain to close over it (state 4) and open again (state 8): two transitions in a row (the user,
    # the Pocket, 2026-12-09). With the Plus on, coming from a course, that first state puts the black cover up
    # instead of clearing it: the curtain closes over black, unseen, and only its opening shows. (From the character
    # select the wallpaper is already up, and the close / open stays as it was.)
    FROM_COURSE = 0x10ED0C              # (spare RAM) set at a course's end, cleared by the select's first state
    mark = rom.place_code(f"""
    move.w #20,0x10806C                 | as the original (course step 20)
    st 0x{FROM_COURSE:X}
    rts
""", why="a course's end: going back to the course select")
    rom.write(0x9D76, jsr(mark), expect=bytes.fromhex("3B7C0014006C"), why="a course's end: marked for the select")
    sel0 = rom.place_code(f"""
    tst.b 0x{PLUS_OFF:X}
    bne.s 9f
    tst.b 0x{FROM_COURSE:X}
    beq.s 9f
    clr.b 0x{FROM_COURSE:X}
    jmp 0x{wipe:X}                      | the black cover (the select then sets 0x38(a5) itself)
9:  clr.b 0x{FROM_COURSE:X}
    jmp 0xC004C2                        | as the original: the fix layer cleared
""", why="the course select's first state: black after a course")
    rom.write(0x835E, jsr(sel0), expect=jsr(0xC004C2), why="the course select after a course: one opening (console)")

    # A course's end (0xAC26) shows the 1UP screen (an extra try, with COURSE BONUS on) after the novice and expert
    # courses (the professional one: after its bit 3 in 0x108092). In 2P CHALLENGE tries don't count: it came up
    # in the middle of a 2P game (the user, 2026-12-10). With 2P on (patch 250's TWO_P), it's skipped as after the
    # practice course (0xAC70).
    TWO_P = 0x10EC28                    # patch 250's: 0 = off
    no_1up = rom.place_code(f"""
    tst.b 0x{TWO_P:X}
    bne.s 1f
    tst.w 0x108086                      | as the original: the practice course gets none
    beq.s 1f
    jmp 0xAC2E
1:  jmp 0xAC70
""", why="2P: no 1UP screen")
    rom.write(0xAC26, bytes.fromhex("4EF9") + no_1up.to_bytes(4, "big") + bytes.fromhex("4E71"),
              expect=bytes.fromhex("4A6D008667000044"), why="a course's end: no 1UP in 2P")

    # The smaller rod (patch 100, the lower difficulties): the countdown's hands hold the full-size ball, and the rod
    # that takes over when they go is the 80% one - a jump in one frame. With the Plus on, after the hands go (the
    # white lines with them) the rod starts at full size and shrinks to the 80% one over SHRINK_FRAMES frames, through
    # drawn sizes (art/rod/ball_px23-20_N.png, tools/make_rod_art.py: each kept centred as the 80% one sits). Only
    # the ball alone (piece entries 0x51E54-0x51E64, the rod's look while it blinks before play) - any other picture
    # goes on as patch 100 has it. (The user's pick, 2026-12-10, mock-up rod_shrink5.)
    SHRINK_FRAMES = 30                  # how long the shrink takes (60 = a second)
    import os as _os
    from png_tiles import read_indices as _read, neo_to_rgb as _rgb
    _art = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "art", "rod")
    ROD_PAL = [0x0000, 0x0000, 0x3211, 0x7222, 0x5343, 0x7444, 0x1554, 0x7555, 0x3666, 0x7AAA, 0x5CCC, 0x7FFF,
               0x0D83, 0x0532, 0x0888, 0x397E]   # palette 224 (as patch 100)
    rpal = [_rgb(w) for w in ROD_PAL]
    rpal[0] = (255, 0, 255)
    BALL_ALONE = [0x51E54, 0x51E58, 0x51E5C, 0x51E60, 0x51E64]
    SIZES = [24, 23, 22, 21, 20, 19]    # 24: the original's own list, 19: patch 100's
    lists = []                          # per size 23-20, per frame: the list's bytes
    orig_lists = []
    for e in BALL_ALONE:
        v = rom.u32(e)
        assert v >> 29 == 1 and ((v >> 24) & 31) == 1 and ((v >> 20) & 15) == 1, "0x%X: not a 2 x 2 list" % e
        orig_lists.append(e + (v & 0xFFFFF))
    for size in SIZES[1:-1]:
        for n, at in enumerate(orig_lists):
            px = _read(_os.path.join(_art, "ball_px%d_%d.png" % (size, n)), rpal)
            new = bytearray(rom.data[at:at + 10])
            for k in range(4):
                c, r = divmod(k, 2)
                block = [row[16 * c:16 * c + 16] for row in px[16 * r:16 * r + 16]]
                t = rom.add_sprite_tile(block, why="rod shrink %d px" % size, share=True)
                new[2 + 2 * k:4 + 2 * k] = t.to_bytes(2, "big")
            lists.append(bytes(new))
    steps = [min(5, round(5 * (t + 1) / SHRINK_FRAMES)) for t in range(SHRINK_FRAMES)]   # size index per frame
    ROD_T = 0x10ED0E                    # (spare RAM) 0 = waiting for the hands, 0x80 = hands seen, 1-N shrinking,
    OBJ5 = 0x100000 + 5 * 128           #   0xFF done. Object 5: the countdown's hands
    prev_vbl = rom.u32(0x1292 + 2)
    assert rom.data[0x1292:0x1294] == bytes.fromhex("4EB9")
    prev_piece = rom.u32(0x2D0C + 2)    # patch 100's piece_list (it goes on to patch 050's)
    assert rom.data[0x2D0C:0x2D0E] == bytes.fromhex("4EB9")
    # The fixed half's free space from FREE_START (0x0F1000) is used up here: new code goes on in the next unused
    # run, 0x0E938C-0x0EEFFF (23 KB; patch 100 keeps its rod boxes at 0x0E9400, 18 bytes).
    assert rom.next_free > 0x0F1000 and all(b == 0xFF for b in rom.orig[0x0E9420:0x0EF000])
    rom.next_free = 0x0E9420
    shrink = rom.place_code(f"""
    bra.w vbl                           | +0 the vblank chain (0x1292): the shrink's clock
    bra.w piece                         | +4 the sprite builder's piece list (0x2D0C)
vbl:
    tst.b 0x{PLUS_OFF:X}
    bne.s 9f
    cmpi.w #32,0x10806C                 | the countdown
    beq.s 1f
    clr.b 0x{ROD_T:X}                   | (any other step: ready for the next)
    bra.s 9f
1:  move.b 0x{ROD_T:X},%d0
    bne.s 2f
    cmpi.w #0xFFFF,0x{OBJ5 + 2:X}       | the hands up: seen
    beq.s 9f
    move.b #0x80,0x{ROD_T:X}
    bra.s 9f
2:  cmpi.b #0x80,%d0
    bne.s 3f
    cmpi.w #0xFFFF,0x{OBJ5 + 2:X}       | the hands gone: the shrink starts
    bne.s 9f
    move.b #1,0x{ROD_T:X}
    bra.s 9f
3:  cmpi.b #{SHRINK_FRAMES},%d0
    bhs.s 4f
    addq.b #1,0x{ROD_T:X}
    bra.s 9f
4:  st 0x{ROD_T:X}
9:  jmp 0x{prev_vbl:X}

piece:                                  | a1 = a piece entry -> its list (d0 is the builder's: kept)
    tst.b 0x{PLUS_OFF:X}
    bne.s 9f
    cmpa.l #0x{BALL_ALONE[0]:X},%a1
    bcs.s 9f
    cmpa.l #0x{BALL_ALONE[-1]:X},%a1
    bhi.s 9f
    move.w 0x10800A,%d1                 | the smaller rod's levels (patch 100's table)
    andi.w #7,%d1
    move.b small(%pc,%d1.w),%d1
    beq.s 9f
    moveq #0,%d1
    move.b 0x{ROD_T:X},%d1
    beq.s 9f
    cmpi.b #{SHRINK_FRAMES},%d1
    bhi.s 9f
    move.b steps-1(%pc,%d1.w),%d1       | the size: 0 = the full ball, 5 = the 80% one
    cmpi.b #5,%d1
    beq.s 9f
    move.l %a1,%d2                      | the frame: (entry - first) / 4
    subi.l #0x{BALL_ALONE[0]:X},%d2
    lsr.w #2,%d2
    mulu.w #5,%d1
    add.w %d2,%d1
    add.w %d1,%d1
    add.w %d1,%d1
    movea.l table(%pc,%d1.w),%a1
    rts
9:  jmp 0x{prev_piece:X}
small: .byte {", ".join(str(s) for s in [1, 1, 1, 0, 0, 0, 0, 0])}
steps: .byte {", ".join(str(s) for s in steps)}
    .even
table:
{chr(10).join("    .long 0x%X" % a for a in orig_lists)}
{chr(10).join("    .long list_%d" % k for k in range(len(lists)))}
{chr(10).join("list_%d: .byte %s" % (k, ", ".join("0x%02X" % b for b in l)) for k, l in enumerate(lists))}
""", why="the smaller rod: a shrink after the countdown's hands")
    # The rod's look each frame (0x18A4A) blinks it before play (bit 1 of +11 from 0x10A883's bit 0) and goes on
    # to patch 100's boxes (jmp at 0x18AAC): during the shrink it's shown every frame instead.
    boxes100 = rom.u32(0x18AAC + 2)
    assert rom.data[0x18AAC:0x18AAE] == bytes.fromhex("4EF9")
    solid = rom.place_code(f"""
    tst.b 0x{PLUS_OFF:X}
    bne.s 9f
    cmpi.b #0x80,0x{ROD_T:X}            | the hands just gone: the shrink starts on this frame
    bne.s 1f
    cmpi.w #0xFFFF,0x{OBJ5 + 2:X}
    bne.s 9f
    move.b #1,0x{ROD_T:X}
1:  tst.b 0x{ROD_T:X}
    beq.s 9f
    cmpi.b #{SHRINK_FRAMES},0x{ROD_T:X}
    bhi.s 9f
    bclr #1,11(%a1)                     | shown (no blink) while it shrinks
9:  jmp 0x{boxes100:X}
""", why="the rod shrink: no blink while it shrinks")
    rom.write(0x18AAC + 2, solid.to_bytes(4, "big"), expect=boxes100.to_bytes(4, "big"),
              why="the rod's look: shown through its shrink")
    rom.write(0x1292 + 2, (shrink).to_bytes(4, "big"), expect=prev_vbl.to_bytes(4, "big"),
              why="vblank: the rod shrink's clock")
    rom.write(0x2D0C + 2, (shrink + 4).to_bytes(4, "big"), expect=prev_piece.to_bytes(4, "big"),
              why="sprite builder: the rod shrink's sizes")

    # The title menu's OPTIONS (patch 020's line "     OPTIONS      ", 18 wide from column 11) sat half a letter
    # left of the middle, ARCADE and 2P CHALLENGE on it (7 letters can't centre in 18): the user found it too far
    # left (2026-12-10). A column to the right - half a letter right of the middle instead.
    old_opt, new_opt = b"     OPTIONS      \0", b"      OPTIONS     \0"
    hits = [i for i in range(0x0F1000, 0x100000) if rom.data[i:i + len(old_opt)] == old_opt]
    assert len(hits) == 1, hits
    rom.write(hits[0], new_opt, expect=old_opt, why="the title menu: OPTIONS a column right")

    # The smaller rod's hands (the user's touch-ups, 2026-12-10): the outline hand C shows in play (pictures
    # 0x51DD0-0x51DE0) and the shocked hands before a miss (0x51E40-0x51E50) - their lines stopped short of the 80%
    # ball. art/rod/hand_hold.png / hand_shock.png: 56 x 56 from 16 px up and left of the ball's 24 x 24 corner, the
    # hands with the 80% ball; white = a line, magenta = nothing. Every ball frame of the pose gets the same lines
    # (the ball itself stays patch 100's). With the Plus on, at the smaller rod's levels.
    from png_tiles import read_rgba as _rgba
    POSES = {"hand_hold": [0x51DD0, 0x51DD4, 0x51DD8, 0x51DDC, 0x51DE0],
             "hand_shock": [0x51E40, 0x51E44, 0x51E48, 0x51E4C, 0x51E50]}
    WHITE = {0: 11, 5: 1}               # the outline's white per palette offset (224: 11, 229: 1)
    import importlib.util as _ilu
    _spec = _ilu.spec_from_file_location("_p100", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                                                                "100_rod_size.py"))
    p100 = _ilu.module_from_spec(_spec)
    _spec.loader.exec_module(p100)
    # (rom.sprite_tile reads the original C ROM: patch 100's pictures, found as it found them)
    ball_px = [[row[:24] for row in p100.Picture(rom, e).px[:24]] for e in p100.BALL_ENTRIES]
    small80 = [_read(_os.path.join(_art, "ball_80_%d.png" % n), rpal) for n in range(5)]
    hand_lists = []                     # (entry, list bytes)
    for name, entries in POSES.items():
        edit = [[rgb for rgb, a in row] for row in _rgba(_os.path.join(_art, name + ".png"))]
        assert len(edit) == 56 and all(len(row) == 56 for row in edit), name
        for entry in entries:
            pic = p100.Picture(rom, entry)
            n, bx, by = pic.find(ball_px)
            px = [row[:] for row in pic.px]
            for j in range(24):
                for i in range(24):
                    if ball_px[n][j][i]:
                        px[by + j][bx + i] = 0
            inball = set()
            for j in range(32):
                for i in range(32):
                    if small80[n][j][i]:
                        inball.add((by + j, bx + i))
                        if not px[by + j][bx + i]:
                            px[by + j][bx + i] = small80[n][j][i]
            poff = {}
            for k, (p, t) in enumerate(pic.tiles):
                c, r = divmod(k, pic.rows)
                for y in range(16):
                    for x in range(16):
                        poff[(16 * r + y, 16 * c + x)] = p
            for y in range(56):
                for x in range(56):
                    q = (by - 16 + y, bx - 16 + x)
                    if q in inball:
                        continue
                    c = tuple(edit[y][x])
                    if c == (255, 255, 255):
                        px[q[0]][q[1]] = WHITE[poff[q]]
                    elif c == (255, 0, 255):
                        px[q[0]][q[1]] = 0
            new = bytearray(rom.data[pic.at:pic.at + pic.size])
            for k, (p, t) in enumerate(pic.tiles):
                c, r = divmod(k, pic.rows)
                block = [row[16 * c:16 * c + 16] for row in px[16 * r:16 * r + 16]]
                if block == [row[16 * c:16 * c + 16] for row in pic.px[16 * r:16 * r + 16]]:
                    continue
                t2 = rom.add_sprite_tile(block, why="the smaller rod's hands (%s)" % name, share=True)
                at = 2 + 2 * k if pic.fmt == 1 else 3 * k + 1
                new[at:at + 2] = t2.to_bytes(2, "big")
            hand_lists.append((entry, bytes(new)))
    prev_hands = rom.u32(0x2D0C + 2)
    hands = rom.place_code(f"""
    tst.b 0x{PLUS_OFF:X}
    bne.s 9f
    move.w 0x10800A,%d1                 | the smaller rod's levels (patch 100's table)
    andi.w #7,%d1
    move.b small(%pc,%d1.w),%d1
    beq.s 9f
    move.l %a0,-(%sp)
    lea pairs(%pc),%a0
1:  cmpa.l (%a0)+,%a1
    beq.s 2f
    addq.l #4,%a0
    tst.l (%a0)
    bne.s 1b
    movea.l (%sp)+,%a0
    bra.s 9f
2:  movea.l (%a0),%a1
    movea.l (%sp)+,%a0
    rts
9:  jmp 0x{prev_hands:X}
small: .byte 1, 1, 1, 0, 0, 0, 0, 0
    .even
pairs:
{chr(10).join("    .long 0x%X, hl_%d" % (e, k) for k, (e, _) in enumerate(hand_lists))}
    .long 0
{chr(10).join("hl_%d: .byte %s%s    .even" % (k, ", ".join("0x%02X" % b for b in l), chr(10)) for k, (_, l) in enumerate(hand_lists))}
""", why="the smaller rod's hands: the user's touch-ups")
    rom.write(0x2D0C + 2, hands.to_bytes(4, "big"), expect=prev_hands.to_bytes(4, "big"),
              why="sprite builder: the smaller rod's touched-up hands")

    # The 1UP screen's orange background (20 columns from sprite 1, filled row by row from 0x2bbe4 at
    # 0x16208) was made a full 32 tiles tall from line 0 (SCB3 0xF820, 0x162C6), so it showed in the TV's border above and below the picture (the user's photo, 2026-11-16;
    # MAME shows only the picture's lines 16-239). With the Plus on, the columns stay where they were (their rows
    # differ, so moving them would move the gradient) but stop after 15 tiles (line 239), and their first tile (lines
    # 0-15) is made blank (tile 0, attribute 0).
    trim = rom.place_code(f"""
    move.w #0xF820,%d7                  | as the original: from line 0, 32 tiles
    tst.b 0x{PLUS_OFF:X}
    bne.s 1f
    movem.l %d1-%d2,-(%sp)
    move.w #1,2(%a0)                    | one word at a time
    move.w %d0,%d2
    andi.w #0x1FF,%d2
    lsl.w #6,%d2                        | the first column's SCB1
    moveq #19,%d1                       | sprite 1: 20 columns
2:  move.w %d2,-2(%a0)
    move.w #0,(%a0)                     | row 0: tile 0
    move.w #0,(%a0)                     | attribute 0
    addi.w #64,%d2
    dbf %d1,2b
    move.w #0x200,2(%a0)
    move.w %d0,%d2
    addi.w #0x200,%d2
    move.w %d2,-2(%a0)                  | back to this sprite's SCB3
    movem.l (%sp)+,%d1-%d2
    move.w #0x{(496 << 7) | 15:04X},%d7             | from line 0, 15 tiles (to line 239)
1:  move.w %d7,(%a0)
    rts
""", why="the 1UP screen's background: the picture's lines only")
    # (Only the wide background: the narrow one at 0x16290 - one tile repeated, the lady's screen and the man's other
    # one - is left as it was: the user, 2026-12-10, on the Pocket, which shows the top border - it looked cropped.)
    rom.write(0x162D8, jsr(trim), expect=bytes.fromhex("3E3CF8203087"), why="the 1UP screen: no orange in the border")

    # The practice course's rules ticker (its tour; the user's own words, 2026-12-10). The original's six lines (scripts
    # 166-170, English - 161-165 are the Japanese - each two lines in a box, scrolling up a line a step):
    #   FOR THIS COURSE ONLY,YOU MAY / CONTINUE THE GAME EVEN IF THE / "ZAP-ROD" TOUCHES THE COURSE /
    #   (TWICE) OR IF THE TIME RUNS OUT. / HOWEVER,NO "ZAP-ROD" ARE ADDED / WHEN YOU FINISH THE COURSE.
    # With the Plus on, the five steps (0xC8B6 / C914 / C972 / C9D0 / ...) take the English scripts from a table of
    # our own; the Japanese and the cabinet's keep the originals. The font: 2 tiles tall, palette 6, A-O 0xEC1+, P-Z
    # 0xEE0+, the lower half 16 on; an apostrophe drawn here (from the quote mark, one tick).
    TICKER = ["USE THIS COURSE TO HONE YOUR",
              "SKILLS. YOU CAN SURVIVE TWO ZAPS,",
              "BUT DON'T LET THE TIMER RUN OUT.",
              "TRY DIFFERENT ROD SPEEDS IN THE",
              "PAUSE MENU TO SUIT YOUR PLAYING",
              "STYLE."]
    INNER = 34                                              # the box's inside: columns 3-36
    E = 14                                                  # the box's black
    tick = [[E] * 8 for _ in range(8)]
    for y, row in ((1, "EEE11EEE"), (2, "EEE11EEE"), (3, "EEEE2EEE"), (4, "EEE2EEEE")):
        tick[y] = [int(c, 16) for c in row]
    apos = rom.add_fix_tile(tick, why="the practice ticker's apostrophe")
    special = {" ": (0xEC0, 0xEC0), "-": (0xEEB, 0xEFB), ",": (0xEEC, 0xEFC), '"': (0xEED, 0xEC0),
               ".": (0xEC0, 0xEFD), "(": (0xEEE, 0xEFE), ")": (0xEEF, 0xEFF), "'": (apos, 0xEC0)}
    def glyph(c):
        if c in special:
            return special[c]
        top = 0xEC1 + ord(c) - ord("A") if c <= "O" else 0xEE0 + ord(c) - ord("P")
        return top, top + 16
    def runs(tiles):                                        # a row of tile numbers -> runs (control, hi, lows)
        out, i = b"", 0
        while i < len(tiles):
            hi = tiles[i] >> 8
            j = i
            while j < len(tiles) and tiles[j] >> 8 == hi and j - i < 64:
                j += 1
            out += bytes([0x40 | (j - i - 1), 0x60 | hi]) + bytes(t & 0xFF for t in tiles[i:j])
            i = j
        return out
    def script(first, second):
        rows = [[0x5EE] + [0x5EF] * INNER + [0x600]]
        for k, line in enumerate((first, second)):
            assert len(line) <= INNER and all(c in special or "A" <= c <= "Z" for c in line), line
            g = [glyph(c) for c in line.ljust(INNER)]
            rows += [[0x601] + [t for t, _ in g] + [0x602], [0x611] + [b for _, b in g] + [0x612]]
            if k == 0:
                rows.append([0x601] + [0xEC0] * INNER + [0x602])
        rows.append([0x5FE] + [0x5FF] * INNER + [0x610])
        body = b""
        for r, row in enumerate(rows):
            body += runs(row) if r == 0 else bytes([0x80 | runs(row)[0], 0x01]) + runs(row)[1:]
        return bytes.fromhex("7056") + body + b"\0"
    old_first = rom.u32(0x2D708 + 4 * 166)
    assert rom.data[old_first:old_first + 2] == bytes.fromhex("7056")
    scripts = [script(TICKER[k], TICKER[k + 1]) for k in range(5)]
    table = rom.alloc(4 * 5)
    for k, s in enumerate(scripts):
        at = rom.alloc(len(s))
        rom.write(at, s, why="the practice ticker: line %d" % (k + 1))
        rom.write(table + 4 * k, at.to_bytes(4, "big"), why="the practice ticker's table")
    pick = rom.place_code(f"""
    lea 0x2D708,%fp                     | the game's script table
    tst.b 0x{PLUS_OFF:X}
    bne.s 1f
    cmpi.w #166,%d0
    blo.s 1f                            | Japanese: the original
    cmpi.w #170,%d0
    bhi.s 1f
    lea 0x{table - 4 * 166:X},%fp       | the new English lines (as if the table)
1:  rts
""", why="the practice ticker: the new text")
    lea = bytes.fromhex("4DF90002D708")
    found = [a for a in range(0xC8B6, 0xCA60, 2) if rom.data[a:a + 6] == lea]
    assert len(found) == 5, [hex(a) for a in found]
    for a in found:
        rom.write(a, jsr(pick), expect=lea, why="the practice ticker: the new text")

    # The options and sound test pages redone (the user's design, 2026-12-10, from the 2P rules screen): the scrolling
    # wallpaper in green (colour set 2), the page's name in the big heading font (palette 9, as patch 250's) at the
    # top, the rows in a framed box tight around them (fix columns 4-35, from row 6), and the explanation box (patch
    # 070's, full width) two rows higher, at row 20. The rows' font has see-through gaps, so black sprites back the
    # box's rows (sprites 190-204, a 16 x 16 solid tile in palette 240, colour 1 - as patch 250's winner box). The
    # options only exist on the console / standard MVS, so nothing here reaches the cabinet's game.
    # Patch 170's code is hooked by pattern: its set-up (clr.b OCUR), its way out (move.b #4,PAL_REQ) and the title
    # each page drew (lea title; move.w #vram,d0; move.w #0xF000,d1; bsr.w draw_str) - the frame, heading and backing
    # are drawn there when the heading's first cell isn't in VRAM (each page change clears the fix layer).
    # Texts (the user's): the sound test's "<<A>> PLAYS IT - <<B>> STOPS IT." loses both IT; SOUND TEST's
    # explanation has a comma for its hyphen.
    from patchlib import load_patch, fix_vram, find_all, find_once, heading_tiles
    m070, m170, m240 = load_patch("070_instructions.py"), load_patch("170_options.py"), load_patch("240_difficulty.py")
    h070 = m070.halves
    m070.halves = lambda ch: {"<": (0xEE, 0xFE), ">": (0xEF, 0xFF), ",": (0xC0, 0xFC)}.get(ch) or h070(ch)
    OPT_BOX_ROW, OPT_BOX_COL, OPT_BOX_W = 6, 4, 32
    EXPLAIN_ROW = 20
    HEAD_ROW = 3
    BG_SET = 2                                              # green (its colours: 0x4800C + 0x6A40)
    SPR0, SPR_N = 190, 15                                   # the backing: 15 sprites x 16 px from column 5
    RAM20 = 0x10EF00
    OWN_PAL_REQ, OCUR = RAM20 + 6, RAM20 + 8
    BOX_REQ170 = 0x10EC22
    BG_REQ, RULES_UP, PAL9_REQ = 0x108072, 0x10EC3E, 0x10EC2D
    new_text = {("HEAR ALL OF THE MUSIC - SOUND", "EFFECTS AND VOICES IN THE GAME."):
                ("HEAR ALL OF THE MUSIC, SOUND", "EFFECTS AND VOICES IN THE GAME."),
                ("LEFT AND RIGHT PICK A NUMBER.", "<<A>> PLAYS IT - <<B>> STOPS IT."):
                ("LEFT AND RIGHT PICK A NUMBER.", "<<A>> PLAYS - <<B>> STOPS.")}
    seen = set()
    for lines in m170.DESCRIBE + m170.SOUND_DESCRIBE + m240.BOXES:
        old = m070.screen(*lines)
        if old in seen:
            continue
        seen.add(old)
        new = bytearray(m070.screen(*new_text.get(lines, lines)))
        assert len(new) == len(old) and new[:2] == b"\x70\x56"
        new[:2] = fix_vram(2, EXPLAIN_ROW).to_bytes(2, "big")
        sites = find_all(rom, old)
        assert sites, "options box %r" % (lines,)
        for at in sites:
            rom.write(at, bytes(new), expect=old, why="options: the explanation box at row %d: %s / %s"
                      % ((EXPLAIN_ROW,) + new_text.get(lines, lines)))

    def page(title, rows):
        """A page's fix runs (the heading, the frame, the blank row under its top), its marker (VRAM, word)."""
        cells = {}
        top, bottom = heading_tiles(title)
        c0 = 20 - len(title)
        for i, (a, b) in enumerate(zip(top, bottom)):
            cells[(c0 + i, HEAD_ROW)], cells[(c0 + i, HEAD_ROW + 1)] = 0x9000 | a, 0x9000 | b
        h = 2 * rows + 3                                    # border, blank, the rows with blanks between, blank, border
        r0, k0, w = OPT_BOX_ROW, OPT_BOX_COL, OPT_BOX_W
        for r in range(h):
            for k in range(w):
                if r == 0: t = 0x5EE if k == 0 else (0x600 if k == w - 1 else 0x5EF)
                elif r == h - 1: t = 0x5FE if k == 0 else (0x610 if k == w - 1 else 0x5FF)
                elif k == 0: t = 0x601 if r % 2 else 0x611
                elif k == w - 1: t = 0x602 if r % 2 else 0x612
                elif r == 1: t = 0xEC0                      # the blank row above the first (the backing starts under it)
                else: continue
                cells[(k0 + k, r0 + r)] = 0x6000 | t
        out = []
        for row in range(32):
            cols = sorted(c for c, r in cells if r == row)
            while cols:
                start, n = cols[0], 1
                while n < len(cols) and cols[n] == start + n:
                    n += 1
                out += [fix_vram(start, row), n - 1] + [cells[(start + i, row)] for i in range(n)]
                cols = cols[n:]
        return out + [0], (fix_vram(c0, HEAD_ROW), cells[(c0, HEAD_ROW)])
    n_opt, n_snd = len(m170.OPTION_NAMES), len(m170.SOUND_NAMES)
    opt_runs, opt_mark = page("OPTIONS", n_opt)
    snd_runs, snd_mark = page("SOUND TEST", n_snd)
    solid = rom.add_sprite_tile([[1] * 16 for _ in range(16)], why="options: the box's black backing", share=True)
    back_tile, back_attr = solid & 0xFFFF, (240 << 8) | ((solid >> 16) << 4)
    back_y = 8 * (OPT_BOX_ROW + 2 - 2)                      # from the first row (screen y = (row - 2) x 8)
    back_scb3 = lambda rows: (((496 - back_y) & 0x1FF) << 7) | rows   # a 16 px tile a row (the row and the blank under it)
    words = lambda v: ", ".join("0x%04X" % (x & 0xFFFF) for x in v)

    wall = find_once(rom, bytes.fromhex("33FC00010010807213FC00010010EC3E"), "patch 250's wallpaper_on") + 8
    opts = f"""
    bra.w set_up                        | +0 options: the set-up (in place of clr.b OCUR)
    bra.w way_out                       | +4 options: the way out (in place of move.b #4,PAL_REQ)
    bra.w opt_page                      | +8 the options' title
    bra.w snd_page                      | +12 the sound test's title

set_up:
    clr.b 0x{OCUR:X}
    move.w #{BG_SET},0x{BG_REQ:X}
    movem.l %d0-%d7/%a0-%a6,-(%sp)
    lea 0x108000,%a5
    move.w -21782(%a5),-(%sp)           | the colour queue's length (0x1F9A)
    jsr 0x1B372                         | the wallpaper, built now (the vblank's screen work, 0x39BC, is held off
    move.w (%sp)+,-21782(%a5)           | while the options are up; it clears the request) - its colours' queue
    movem.l (%sp)+,%d0-%d7/%a0-%a6      | entry dropped (the queue waits too, and would colour the title)
    jsr 0x{wall:X}                      | patch 250's: the scroll on, the heading's colours
    bset #7,0x104B6F                    | the next vblank's start: the wallpaper's colours into palette 16
1:  tst.b 0x104B6F
    bmi.s 1b
    movem.l %a0-%a1,-(%sp)
    lea 0x{0x4800C + 0x6A40:X},%a0
    lea 0x400200,%a1
    moveq #7,%d0
2:  move.l (%a0)+,(%a1)+
    dbf %d0,2b
    movem.l (%sp)+,%a0-%a1
    rts

way_out:
    move.b #4,0x{OWN_PAL_REQ:X}
    clr.b 0x{RULES_UP:X}
    move.b #2,0x{PAL9_REQ:X}
    lea 0x3C0000,%a0                    | every sprite's height to 0
    move.w #1,4(%a0)
    move.w #0x8201,(%a0)
    nop
    nop
    move.w #380,%d0
1:  move.w #0,2(%a0)
    dbf %d0,1b
    move.w #0x40,%d1                    | the wallpaper's tiles out of sprites 1-30 (the title's background uses
    moveq #9,%d2                        | them too but rewrites only its top rows): 3 sprites a vblank, at its start
2:  bset #7,0x104B6F
3:  tst.b 0x104B6F
    bmi.s 3b
    move.w #1,4(%a0)                    | (the vblank's fix work changes the step)
    move.w %d1,(%a0)
    move.w #3 * 64 - 1,%d0
4:  move.w #0,2(%a0)
    dbf %d0,4b
    addi.w #3 * 64,%d1
    dbf %d2,2b
    rts

opt_page:
    movem.l %d0-%d3/%a0-%a2,-(%sp)
    move.w #0x{opt_mark[0]:X},%d0
    move.w #0x{opt_mark[1]:X},%d1
    lea opt_runs(%pc),%a2
    move.w #0x{back_scb3(n_opt):X},%d2
    bra.s draw_page
snd_page:
    movem.l %d0-%d3/%a0-%a2,-(%sp)
    move.w #0x{snd_mark[0]:X},%d0
    move.w #0x{snd_mark[1]:X},%d1
    lea snd_runs(%pc),%a2
    move.w #0x{back_scb3(n_snd):X},%d2
draw_page:                              | d0 / d1 = the marker cell and its word, a2 = the runs, d2 = the backing's SCB3
    lea 0x3C0000,%a0
    move.w %d0,(%a0)
    nop
    nop
    nop
    nop
    cmp.w 2(%a0),%d1
    beq.w 9f                            | drawn already
    move.w #32,4(%a0)                   | the fix runs: along a row
1:  move.w (%a2)+,%d0
    beq.s 3f
    move.w %d0,(%a0)
    move.w (%a2)+,%d3
2:  move.w (%a2)+,2(%a0)
    dbf %d3,2b
    bra.s 1b
3:  move.w #1,4(%a0)                    | the backing: SCB1, a column's tiles
    move.w #{SPR0 * 64},%d0
    moveq #{SPR_N - 1},%d3
4:  move.w %d0,(%a0)
    moveq #{n_opt - 1},%d1                | (the sound test shows fewer)
5:  move.w #0x{back_tile:04X},2(%a0)
    nop
    move.w #0x{back_attr:04X},2(%a0)
    dbf %d1,5b
    addi.w #64,%d0
    dbf %d3,4b
    move.w #0x{0x8000 + SPR0:X},(%a0)   | SCB2 - 4
    moveq #{SPR_N - 1},%d3
6:  move.w #0x0FFF,2(%a0)
    dbf %d3,6b
    move.w #0x{0x8200 + SPR0:X},(%a0)
    move.w %d2,2(%a0)
    moveq #{SPR_N - 2},%d3
7:  move.w #0x40,2(%a0)                 | (sticky)
    dbf %d3,7b
    move.w #0x{0x8400 + SPR0:X},(%a0)
    move.w #0x{(8 * (OPT_BOX_COL + 1)) << 7:X},2(%a0)
9:  movem.l (%sp)+,%d0-%d3/%a0-%a2
    rts

opt_runs: .word {words(opt_runs)}
snd_runs: .word {words(snd_runs)}
"""
    ob = rom.place_code(opts, why="the options / sound test pages redone")
    pat = bytes.fromhex("13FC00010010EC22") + bytes.fromhex("42390010EF08")
    at = find_once(rom, pat, "patch 170's set-up") + 8
    rom.write(at, jsr(ob), expect=pat[8:], why="options: the wallpaper, the heading's colours")
    pat = bytes.fromhex("50F9") + BLACK_BD.to_bytes(4, "big") + bytes.fromhex("13FC00040010EF064E75")
    at = find_once(rom, pat, "patch 170's way out (this patch's black backdrop, ex:)", lo=0x0E0000) + 6
    rom.write(at, jsr(ob + 4) + b"\x4E\x71", expect=pat[6:14], why="options: leaving - the wallpaper off")
    for title, entry in (("OPTIONS", ob + 8), ("SOUND TEST", ob + 12)):
        mid = bytes.fromhex("303C") + fix_vram(20 - len(title) // 2, m170.TITLE_ROW).to_bytes(2, "big") \
            + bytes.fromhex("323CF0006100")
        hits = [a - 4 for a in find_all(rom, mid) if rom.data[a - 4:a - 2] == bytes.fromhex("43FA")]
        assert len(hits) == 1, "patch 170's %s title" % title
        rom.write(hits[0], jsr(entry) + bytes.fromhex("6008"), expect=rom.data[hits[0]:hits[0] + 8],
                  why="options: %s in the heading font, the frame and backing" % title)

    # TIME TRIAL, step 1 (the user's design, 2026-12-10 - TODO.md has the whole plan): on the title menu under ARCADE;
    # its rules screen as 2P CHALLENGE's (patch 250's builder, its wallpaper and arrows); START -> the course select
    # (the character select's own way out, as 2P does; the man; practice still on it); BACK TO TITLE ends the game as
    # 2P's does. For now the course then plays as ARCADE. The title menu (patch 020's title_frame, at 0xE56A) is
    # redone here with four rows; its choices go on to patch 020's ARCADE and OPTIONS and patch 250's 2P CHALLENGE.
    m250 = load_patch("250_two_player.py")
    TT = 0x10ED10                                           # (spare RAM) 0 off, 2 starting, 1 on
    TT_TITLE = "TIME TRIAL"
    TT_LINES = ["PICK A COURSE AND RACE THE GHOST",
                "OF ITS FASTEST RUN. BEAT IT TO SET",
                "A NEW RECORD. A MEMORY CARD KEEPS",
                "YOUR BEST TIMES AND GHOSTS."]
    MENU_ROWS = ["ARCADE", "TIME TRIAL", "2P CHALLENGE", "OPTIONS"]   # drawn as sprites, 11 px apart (the user's
                                                            # pick: the text layer's rows are 8 px, too close)
    menu_lines = ["      ARCADE      ", "    TIME TRIAL    ", "   2P CHALLENGE   ", "      OPTIONS     "]
    assert all(len(s) == 18 for s in menu_lines) and [s.strip() for s in menu_lines] == MENU_ROWS
    MENU_X, MENU_Y, MENU_GAP = 88, 144, 11                  # the rows (sprites): left edge, the first's top, px apart
    MENU_SPR = 180                                          # sprites 180-215 (the title uses 1-20, 220+)
    MENU_PAL_W, MENU_PAL_O = 241, 242                       # sprite palettes (unused on the title)
    LAST = 0x10ED11                                         # (spare RAM) the cursor the rows were drawn for
    PRESS_ROW = 22                                          # the title's PRESS START BUTTON
    MENU20, CURSOR20, START_NEW20, OWN20 = RAM20 + 1, RAM20 + 2, RAM20 + 4, RAM20 + 7
    p2_screen, p2_arrows, p2_blank, p2_atop, p2_abot = m250.rules_screen(rom)     # 2P CHALLENGE's (shown from here)
    m250.TITLE, m250.DESCRIPTION_LINES = TT_TITLE, TT_LINES
    tt_screen, tt_arrows, tt_blank, tt_atop, tt_abot = m250.rules_screen(rom)
    assert (p2_blank, p2_atop, p2_abot) == (tt_blank, tt_atop, tt_abot)
    # The rules screens (2P CHALLENGE's and TIME TRIAL's) are shown from the title menu, as OPTIONS is: BACK leaves
    # the way the options do (patch 170's exit: the logo, then the title with its menu open - the user, 2026-12-10;
    # they used to end the game, on to the eye catcher), START starts the game - whose own rules screen (patch 250's,
    # in its first frame) is then skipped (SHOWN).
    SHOWN = 0x10ED12                                        # (spare RAM) 1 = the rules screen was shown already
    # B goes back a screen (the user, 2026-12-10; the console): the character select -> the title with its menu
    # (as leaving the options); the course select -> the character select (ARCADE) or the title (TIME TRIAL and
    # 2P CHALLENGE have none). Only while the select waits for a choice (0x10A89A: the character select 0, the
    # course select 7-0; a pick sets other values) and before a course has been played (PLAYED: the course
    # select after a course stays as it was). Leaving a game for the title without the BIOS (its SYSTEM_RETURN
    # would play the eye catcher): the game over's clear-up (0x363E), the attract's start (0x10A8, as USER request
    # 2: the RAM cleared, mode 0), the options' way out (the logo, then the title with its menu), then on from the
    # main loop's top with its stack (MAIN_SP, kept each frame).
    PLAYED = 0x10ED13                                       # (spare RAM) 0xFF = a course was reached this game
    MAIN_SP = 0x10ED14                                      # (spare RAM, long) the main loop's stack at its top
    TWO_P250 = m250.TWO_P
    TT_SV = 0x10ED1E                                        # (spare RAM, 3 bytes) the player's level / DIFF, saved
    DIFF240 = 0x10EC26                                      # patch 240's difficulty (minus MVS)
    PAL_SRC = 0x10ED1A                                      # (spare RAM, long) the rules screen's wallpaper colours
    # TIME TRIAL's wallpaper colours (rules screen and course select): "B hot pink" (the user's pick, 2026-12-10,
    # after pink A looked ugly), its background (3) brighter - the user's own edit of the swatch sheet
    # art/time_trial_wallpaper_colours.png. The first 7 are the background, the last 9 the lettering's shades - change any to
    # try other combinations (Neo Geo colour words)
    PINK_A = [0x0000, 0x0000, 0x061A, 0x3406, 0x0518, 0x061A, 0x471C, 0x673F, 0x584E, 0x094E, 0x1A4D, 0x2B4D,
              0x0C5D, 0x1D5C, 0x4D5C, 0x7E5B]   # "D grape" (the user, 2026-12-10); its lettering a sweep, pink to
    # violet, as the original wallpaper's blue to violet ("grape A", the user 2026-12-15: the old shades too flat -
    # they were 0x3D6E, 0x6C6E, 0x2D6E, 0x7C6D, 0x2C6D, 0x5B6C, 0x7B6C, 0x2B6C, 0x5A6B). The pink they made, kept:
    # [0x0000, 0x0000, 0x6B18, 0x3916, 0x3916, 0x6B18, 0x0E2A, 0x5E49, 0x0E49, 0x3E49, 0x6D49, 0x3D48, 0x7C48,
    #  0x5C58, 0x1C58, 0x6B48]
    # Start in the attract (patch 020: to the logo, then the title with its menu): the demo game's sprites, PRESS
    # START BUTTON and its blue backdrop stayed ~3 frames, with a flash of patch 160's "plus" (it lights on the small
    # logo's pink) - the user saw a flicker before the black (2026-12-10). Now all of it goes at once: the text, the
    # sprites (and the vblank's height lists), and at the next vblank's start the backdrop black and the pink gone.
    BLACK_NOW = 0x10ED18                                    # (spare RAM) 1 = black the backdrop at the vblank
    pre = bytes.fromhex("0C7900FC001080526400")
    to_logo = find_once(rom, pre, "patch 020's Start in the attract") + 12
    assert rom.data[to_logo:to_logo + 8] == bytes.fromhex("33FC00080010805E")
    oexit_pat = bytes.fromhex("4EB900C004C24EB9")
    oexit = find_once(rom, oexit_pat, "patch 170's options exit", lo=0x0E0000)
    assert rom.data[oexit + 12:oexit + 20] == bytes.fromhex("4E7113FC00020010"), "patch 170's options exit"
    rules250 = wall - 8 - 32
    assert rom.data[rules250:rules250 + 12] == bytes.fromhex("4BF9001080004EB900C004C2"), "patch 250's rules"
    # patch 020's title_frame (0xE56A's call), its ARCADE and OPTIONS, and patch 250's 2P entry in it
    old_frame = rom.u32(0xE56A + 2)
    pat_title = bytes.fromhex("1039") + CURSOR20.to_bytes(4, "big") + bytes.fromhex("6700")
    at = find_once(rom, pat_title, "patch 020's title menu")
    arcade = at + 8 + int.from_bytes(rom.data[at + 8:at + 10], "big", signed=True)
    two_p = rom.u32(at + 12)                                # patch 250's jsr (in place of cmpi.b #2,d0; bne.s)
    assert rom.data[at + 10:at + 12] == b"\x4E\xB9" and rom.data[at + 16:at + 18] == b"\x61\x00"
    options20 = at + 18 + int.from_bytes(rom.data[at + 18:at + 20], "big", signed=True)
    wall_on = wall - 8                                      # patch 250's wallpaper_on (blue: the course select's)
    prev_main = rom.u32(0x1068)
    prev_vbl = rom.u32(0x1294)
    # each row's 9 sprite tiles: the game's font (fix tiles 0xF00 + character - '0', colours 1-7 and 14) in the top
    # 8 px of a 16 x 16 tile
    def menu_glyph(c):
        if c == " ":
            return [[0] * 8 for _ in range(8)]
        return rom.fix_tile(0xF00 + ord(c) - 0x30)
    menu_tiles, menu_scb, menu_heads = [], [], []
    for k, line in enumerate(menu_lines):
        for col in range(9):
            px = [[0] * 16 for _ in range(16)]
            for half in range(2):
                g = menu_glyph(line[2 * col + half])
                for y in range(8):
                    for x in range(8):
                        px[y][8 * half + x] = g[y][x]
            n = rom.add_sprite_tile(px, why="title menu: '%s' as sprites" % line[2 * col:2 * col + 2], share=True)
            menu_tiles += [n & 0xFFFF, (n >> 16) << 4]
        head = MENU_SPR + 9 * k
        y = MENU_Y + MENU_GAP * k
        menu_heads.append(0x8200 + head)
        menu_scb += [0x8400 + head, MENU_X << 7, 0x8200 + head, (((496 - y) & 0x1FF) << 7) | 1]
        for i in range(9):
            menu_scb += [0x8000 + head + i, 0x0FFF]
            if i:
                menu_scb += [0x8200 + head + i, 0x40]
    menu_scb.append(0)
    assert MENU_SPR + 9 * len(menu_lines) <= 219
    tt = f"""
    bra.w title_frame                   | +0 the title's countdown, each frame (0xE56A)
    bra.w main                          | +4 the main loop
    bra.w vbl                           | +8 the vblank chain (0x1294): the menu's colours
    bra.w skip250                       | +12 patch 250's rules screen: not twice
    bra.w blackout                      | +16 Start in the attract

title_frame:                            | as patch 020's, with four rows
    tst.b 0x{0x10FD82:X}
    bne.s 1f
    tst.b 0x{MENU20:X}
    bne.s 2f
1:  subq.w #1,0x10A8A0                  | (the instructions the call replaced; the caller branches on N)
    rts
2:  clr.w 0x10804A                      | no PRESS START while the menu is up
    cmpi.b #2,0x{MENU20:X}
    beq.s 3f
    move.b #2,0x{MENU20:X}              | the frame it opens: just draw it
    clr.b 0x{CURSOR20:X}
    st 0x{LAST:X}
    bra.w 8f
3:  move.b 0x10FD97,%d0
    or.b 0x10FD9D,%d0
    btst #0,%d0
    beq.s 4f
    subq.b #1,0x{CURSOR20:X}
    bpl.s 4f
    move.b #{len(MENU_ROWS) - 1},0x{CURSOR20:X}
4:  btst #1,%d0
    beq.s 5f
    addq.b #1,0x{CURSOR20:X}
    cmpi.b #{len(MENU_ROWS)},0x{CURSOR20:X}
    bcs.s 5f
    clr.b 0x{CURSOR20:X}
5:  andi.b #0x10,%d0                    | A or Start selects
    or.b 0x{START_NEW20:X},%d0
    beq.s 8f
    bsr.w menu_off
    move.b 0x{CURSOR20:X},%d0
    bne.s 51f
    jmp 0x{arcade:X}                    | ARCADE (it returns N clear)
51: cmpi.b #1,%d0
    beq.s 54f
    cmpi.b #2,%d0
    bne.s 52f
    lea p2_screen(%pc),%a2              | 2P CHALLENGE: its rules, then patch 250's start (it drops one return
    lea p2_arrows(%pc),%a3              | address) - on the blue wallpaper
    move.l #0x{0x4800C + 0x6A20:X},0x{PAL_SRC:X}
    bsr.w inline_rules
    bne.s 56f
    move.b #1,0x{SHOWN:X}
    bsr.w go_black                      | (black before patch 250 hides the sprites: no frame of blue)
    moveq #1,%d0
    bsr.s 53f
    bra.s 9f
53: jmp 0x{two_p:X}
54: lea tt_screen(%pc),%a2              | TIME TRIAL: its rules, then the start - on the pink wallpaper
    lea tt_arrows(%pc),%a3
    pea pink_a(%pc)
    move.l (%sp)+,0x{PAL_SRC:X}
    bsr.w inline_rules
    beq.w tt_start
56: jsr 0x{oexit:X}                     | BACK: as leaving the options
    bra.s 9f
52: jsr 0x{options20:X}                 | OPTIONS
    bra.s 9f
8:  bsr.w draw_menu
9:  move #0,%ccr                        | N clear: the countdown isn't up
    rts

back_b:                                 | B in the character / course select: back a screen
    tst.b 0x{0x10FD82:X}
    bne.s 9f
    cmpi.w #8,0x102960
    beq.s 1f
    clr.b 0x{PLAYED:X}                  | out of a game
9:  rts
1:  tst.w 0x10806E                      | not during a screen change
    bne.s 9b
    move.w 0x10806C,%d0
    cmpi.w #24,%d0                      | the tour on: a course has been reached
    bcs.s 2f
    st 0x{PLAYED:X}
    rts
2:  tst.b 0x{PLAYED:X}
    beq.s 21f
    tst.b 0x{TT:X}                      | a course played: B goes back only in a time trial's course select (to
    beq.s 9b                            | the title - its runs are one course each; the game took B as a pick)
    cmpi.w #20,%d0
    bne.s 9b
21: move.b 0x10FD97,%d1
    or.b 0x10FD9D,%d1
    btst #5,%d1                         | B newly pressed
    beq.s 9b
    cmpi.w #16,%d0
    bne.s 3f
    tst.w 0x10A89A                      | the character select, waiting
    bne.s 9b
    bra.s to_title
3:  cmpi.w #20,%d0
    bne.s 9b
    cmpi.w #16,0x10A8A0                 | the course select, waiting or sliding (its input state; 20 = picked -
    bne.s 9b                            | the slide's position, 0x10A89A, let a B mid-slide through as a pick)
    tst.b 0x{TT:X}
    bne.s to_title
    tst.b 0x{TWO_P250:X}
    bne.s to_title
    move.w #-1,0x10A898                 | ARCADE: back to the character select (its set-up, step 8, as the
    clr.w 0x10A89A                      | instructions' end goes there; these as 0x7734 leaves it)
    clr.w 0x10A89C
    clr.w 0x10A89E
    jsr 0xC004C2
    move.w #8,0x10806C
    rts

to_title:                               | out of the game, to the title with its menu (no BIOS: no eye catcher)
    move.b #1,0x{OWN20:X}               | black first
    jsr 0xC004C2
    bsr.w hide_all
    move.b #3,0x{OWN_PAL_REQ:X}
    bsr.w vwait
    clr.w 0x10A87E
    lea 0x108000,%a5
    jsr 0x363E                          | the game over's clear-up
    clr.b 0x10FDB6                      | (the BIOS's: player 1 not playing)
    bsr.w tt_restore
    move #0x2700,%sr                    | the attract's start (RAM cleared, mode 0) - with the vblank held off,
    jsr 0x10A8                          | as under the BIOS (its RAM half cleared, the vblank's sprite lists ran
    move #0x2000,%sr                    | 65536 long)
    move.w #0x800C,%d0                  | the title's music (MUSIC 01), from the start: the select's played on
    jsr 0x243C                          | into the title (2026-12-10), then a stop left it silent (2026-12-14)
    clr.b 0x{TT:X}
    clr.b 0x{TWO_P250:X}
    clr.b 0x{PLAYED:X}
    jsr 0x{oexit:X}                     | as leaving the options: the logo, then the title with its menu
    move.l 0x{MAIN_SP:X},%sp
    jmp 0x1042

blackout:                               | Start in the attract (in place of move.w #8,DEMO_STEP)
    move.w #8,0x10805E
    movem.l %d0-%d7/%a0-%a6,-(%sp)
    jsr 0xC004C2
    bsr.w hide_all
    lea 0x102160,%a0                    | the vblank's height lists (as patch 250's wallpaper_on)
    move.w #511,%d0
1:  clr.l (%a0)+
    dbf %d0,1b
    move.b #1,0x{BLACK_NOW:X}
    movem.l (%sp)+,%d0-%d7/%a0-%a6
    rts

inline_rules:                           | a2 = the screen, a3 = its arrows: the rules screen over the title; Z set =
    bsr.w rules                         | START, clear = BACK
    tst.w %d4
    rts

skip250:                                | patch 250's rules (in the game's first frame): not again
    lea 0x108000,%a5
    tst.b 0x{SHOWN:X}
    beq.s 1f
    clr.b 0x{SHOWN:X}
    bsr.w game_wall
    addq.l #4,%sp                       | its START: back from it at once
1:  rts

go_black:                               | the backdrop black at the next vblank (OWN: the screen ours)
    move.b #1,0x{OWN20:X}
    move.b #3,0x{OWN_PAL_REQ:X}
    bra.w vwait

game_wall:                              | the game's first frame (2P / TIME TRIAL): the course select's wallpaper,
    bsr.w hide_all                      | which the in-game rules screen used to leave (patch 250's wallpaper_on,
    lea 0x102160,%a0                    | then its way out without the screen) - the user, 2026-12-10. First the
    move.w #511,%d0                     | title's sprites out (their height lists too: the title's colours come
71: clr.l (%a0)+                        | back now, and its logo showed a frame)
    dbf %d0,71b
    lea 0x108000,%a5
    jsr 0x{wall_on:X}
    clr.b 0x{RULES_UP:X}
    move.b #2,0x{BOX_REQ170:X}
    move.b #2,0x{PAL9_REQ:X}
    jsr 0xC004C2
    bra.w vwait

tt_start:                               | as patch 250's 2P start
    bsr.w go_black
    jsr 0xC004C2
    bsr.w hide_all
    move.b #2,0x{TT:X}
    move.b 0x10FD8C,0x{TT_SV:X}         | the difficulty: MVS for a time trial (the user, 2026-12-10), the
    move.b 0x{DIFF240:X},0x{TT_SV + 1:X}  | player's own put back after it (tt_restore)
    st 0x{TT_SV + 2:X}
    move.b #3,0x10FD8C                  | GAME LEVEL 4
    clr.b 0x{DIFF240:X}                 | patch 240's MVS
    movem.l %d0-%d7/%a0-%a6,-(%sp)
    lea 0x108000,%a5
    jsr 0x36C0                          | into the game's settings
    movem.l (%sp)+,%d0-%d7/%a0-%a6
    jsr 0x{arcade:X}
    move #0,%ccr
    rts

tt_restore:                             | the player's difficulty back, after a time trial
    tst.b 0x{TT_SV + 2:X}
    beq.s 1f
    clr.b 0x{TT_SV + 2:X}
    move.b 0x{TT_SV:X},0x10FD8C
    move.b 0x{TT_SV + 1:X},0x{DIFF240:X}
    movem.l %d0-%d7/%a0-%a6,-(%sp)
    lea 0x108000,%a5
    jsr 0x36C0
    movem.l (%sp)+,%d0-%d7/%a0-%a6
1:  rts

draw_menu:                              | the rows as sprites (MENU_SPR on: 9 a row, rows MENU_GAP px apart), redrawn
    lea 0x3C0000,%a0                    | when the cursor moves (LAST = 0xFF: the menu has just opened) or the title
    move.w #0x{menu_heads[0]:X},(%a0)    | has cleared the sprites (the first row's height read back)
    nop
    nop
    nop
    nop
    cmpi.w #0x{menu_scb[3]:X},2(%a0)
    bne.s 0f
    move.b 0x{CURSOR20:X},%d0
    cmp.b 0x{LAST:X},%d0
    beq.w 9f
0:  move.b 0x{CURSOR20:X},0x{LAST:X}
    move.w #32,4(%a0)                   | PRESS START's row cleared (the text layer is over the sprites)
    move.w #0x{fix_vram(11, PRESS_ROW):X},(%a0)  | (its columns only: the edge columns are the screen's black)
    moveq #17,%d0
7:  move.w #0x0F10,2(%a0)
    dbf %d0,7b
    move.w #1,4(%a0)
    lea menu_tiles(%pc),%a1
    move.w #0x{MENU_SPR * 64:X},%d4     | SCB1: each sprite's first tile
    moveq #0,%d5                        | the row
1:  move.w #0x{MENU_PAL_W << 8:X},%d1
    cmp.b 0x{CURSOR20:X},%d5
    bne.s 2f
    move.w #0x{MENU_PAL_O << 8:X},%d1   | the cursor's row: orange
2:  moveq #8,%d3
3:  move.w %d4,(%a0)
    move.w (%a1)+,2(%a0)                | the tile
    move.w (%a1)+,%d2
    or.w %d1,%d2
    move.w %d2,2(%a0)                   | its palette and tile bits
    addi.w #64,%d4
    dbf %d3,3b
    addq.b #1,%d5
    cmpi.b #{len(MENU_ROWS)},%d5
    bne.s 1b
    lea menu_scb(%pc),%a1               | SCB2-4: (VRAM, word) pairs, then 0
4:  move.w (%a1)+,%d0
    beq.s 9f
    move.w %d0,(%a0)
    move.w (%a1)+,2(%a0)
    bra.s 4b
9:  rts

menu_off:                               | the rows' sprites hidden (the chains' heads' heights 0)
    movem.l %d0/%a0-%a1,-(%sp)
    lea 0x3C0000,%a0
    lea menu_heads(%pc),%a1
    moveq #{len(MENU_ROWS) - 1},%d0
1:  move.w (%a1)+,(%a0)
    move.w #0,2(%a0)
    dbf %d0,1b
    st 0x{LAST:X}
    movem.l (%sp)+,%d0/%a0-%a1
    rts

vbl:                                    | the vblank's start: the menu's colours from the title's fix palettes
    tst.b 0x{0x10FD82:X}                | (12 white, 15 orange), as they fade
    bne.s 9f
    tst.b 0x{BLACK_NOW:X}
    beq.s 7f
    clr.b 0x{BLACK_NOW:X}
    move.w #0x8000,0x401FFE             | Start in the attract: black now
    clr.w 0x{0x400000 + 184 * 32 + 18:X}
7:  tst.b 0x{RULES_UP:X}                | our wallpaper screens (options, sound test, the rules) run loops of their
    beq.s 0f                            | own: the frame count the scroll steps by (0x1B45E: still on 2 counts in 8)
    addq.w #1,0x10A882                  | would stand still - on a 1 or a 5 the wallpaper never moved
0:  cmpi.b #2,0x{MENU20:X}
    bne.s 9f
    movem.l %d0/%a0-%a1,-(%sp)
    lea 0x{0x400000 + 12 * 32:X},%a0
    lea 0x{0x400000 + MENU_PAL_W * 32:X},%a1
    moveq #7,%d0
1:  move.l (%a0)+,(%a1)+
    dbf %d0,1b
    lea 0x{0x400000 + 15 * 32:X},%a0
    lea 0x{0x400000 + MENU_PAL_O * 32:X},%a1
    moveq #7,%d0
2:  move.l (%a0)+,(%a1)+
    dbf %d0,2b
    movem.l (%sp)+,%d0/%a0-%a1
9:  jmp 0x{prev_vbl:X}

main:
    lea 8(%sp),%a0                      | (the main loop pushed its top, 0x1042, then called here)
    move.l %a0,0x{MAIN_SP:X}
    bsr.w back_b
    tst.b 0x{0x10FD82:X}
    bne.w 9f
    tst.b 0x{TT:X}
    beq.w 9f
    cmpi.w #8,0x102960
    beq.s 1f
    cmpi.b #1,0x{TT:X}                  | out of the game: time trial is over (not while it's starting)
    bne.w 9f
    clr.b 0x{TT:X}
    bsr.w tt_restore
    bra.w 9f
1:  cmpi.b #2,0x{TT:X}                  | the game has started
    bne.w 9f
    move.b #1,0x{TT:X}
    movem.l %d0-%d7/%a0-%a6,-(%sp)
    move.w #0,0x108EBE                  | the man (no character select)
    bsr.w game_wall
    lea 0x108000,%a5                    | on to the course select, the character select's own way out
    jsr 0x7734
    move.b #4,0x{OWN_PAL_REQ:X}         | the title's colours back, and OWN off (after the wallpaper's build:
    clr.b 0x{OWN20:X}                   | before it, a frame of plain blue)
    movem.l (%sp)+,%d0-%d7/%a0-%a6
9:  jmp 0x{prev_main:X}

rules:                                  | over the title, as the options: OWN on, the wallpaper built here
    move.b #1,0x{OWN20:X}
    lea 0x108000,%a5
    jsr 0xC004C2
    bsr.w hide_all
    move.w #1,0x{BG_REQ:X}              | blue (the course select's)
    movem.l %d0-%d7/%a0-%a6,-(%sp)
    move.w -21782(%a5),-(%sp)           | (see set_up)
    jsr 0x1B372
    move.w (%sp)+,-21782(%a5)
    movem.l (%sp)+,%d0-%d7/%a0-%a6
    jsr 0x{wall:X}
    bsr.w vwait
    movem.l %a0-%a1,-(%sp)              | the wallpaper's colours into palette 16, at the vblank's start
    move.l 0x{PAL_SRC:X},%a0
    lea 0x400200,%a1
    moveq #7,%d0
2:  move.l (%a0)+,(%a1)+
    dbf %d0,2b
    movem.l (%sp)+,%a0-%a1
    move.l %a2,%a1
    lea 0x3C0000,%a0
    move.w #32,4(%a0)
1:  move.w (%a1)+,%d1
    beq.s 3f
    move.w %d1,(%a0)
    nop
    nop
    move.w (%a1)+,%d2
2:  move.w (%a1)+,2(%a0)
    dbf %d2,2b
    bra.s 1b
3:  moveq #0,%d4                        | the choice: 0 START, 1 BACK TO TITLE
    bsr.w start_new
4:  move.l %a3,%a1                     | the arrow at the choice, blanks at the other
    moveq #1,%d3
5:  move.w (%a1)+,%d1
    move.w #0x{tt_blank:X},%d0
    move.w #0x{tt_blank:X},%d2
    cmp.w %d3,%d4
    bne.s 6f
    move.w #0x{tt_atop:X},%d0
    move.w #0x{tt_abot:X},%d2
6:  bsr.w cell
    addq.w #1,%d1
    move.w %d2,%d0
    bsr.w cell
    dbf %d3,5b
    bsr.w vwait
    bsr.w start_new
    move.b %d0,%d6
    move.b 0x10FD97,%d7
    or.b 0x10FD9D,%d7
    andi.b #3,%d7                       | Up / Down: the other choice
    beq.s 7f
    eori.w #1,%d4
7:  move.b 0x10FD97,%d7
    or.b 0x10FD9D,%d7
    btst #5,%d7                         | B: back to the title
    beq.s 71f
    moveq #1,%d4
    bra.s 8f
71: btst #4,%d7                         | A or Start: this one
    bne.s 8f
    tst.b %d6
    beq.s 4b
8:  clr.b 0x{RULES_UP:X}
    move.b #2,0x{BOX_REQ170:X}
    move.b #2,0x{PAL9_REQ:X}
    jsr 0xC004C2
    bsr.w vwait
    rts
cell:                                   | d0 = the word, d1 = VRAM
    move.l %a0,-(%sp)
    lea 0x3C0000,%a0
    move.w %d1,(%a0)
    nop
    nop
    move.w %d0,2(%a0)
    move.l (%sp)+,%a0
    rts
start_new:                              | as patch 020's read_start: d0 = Start newly pressed
    move.b 0x380000,%d0
    not.b %d0
    andi.b #0x05,%d0
    move.b 0x{RAM20 + 3:X},%d1
    move.b %d0,0x{RAM20 + 3:X}
    not.b %d1
    and.b %d1,%d0
    move.b %d0,0x{START_NEW20:X}
    rts
vwait:
    bset #7,0x104B6F
1:  tst.b 0x104B6F
    bmi.s 1b
    rts
hide_all:
    lea 0x3C0000,%a0
    move.w #1,4(%a0)
    move.w #0x8201,(%a0)
    nop
    nop
    move.w #380,%d0
1:  move.w #0,2(%a0)
    dbf %d0,1b
    rts

menu_tiles: .word {words(menu_tiles)}
menu_scb: .word {words(menu_scb)}
menu_heads: .word {words(menu_heads)}
tt_screen: .word {tt_screen}
tt_arrows: .word {", ".join("0x%04X" % a for a in tt_arrows)}
p2_screen: .word {p2_screen}
pink_a: .word {", ".join("0x%04X" % c for c in PINK_A)}
p2_arrows: .word {", ".join("0x%04X" % a for a in p2_arrows)}
"""
    tb = rom.place_code(tt, why="TIME TRIAL: the title menu's row, its rules screen")
    rom.write(0xE56A + 2, (tb).to_bytes(4, "big"), expect=old_frame.to_bytes(4, "big"),
              why="the title menu: four rows (TIME TRIAL under ARCADE)")
    rom.write(0x1068, (tb + 4).to_bytes(4, "big"), expect=prev_main.to_bytes(4, "big"),
              why="main loop: time trial's start (its rules screen)")
    rom.write(to_logo, jsr(tb + 16) + b"\x4E\x71", expect=rom.data[to_logo:to_logo + 8],
              why="Start in the attract: everything black at once (no flicker)")
    rom.write(rules250, jsr(tb + 12), expect=bytes.fromhex("4BF900108000"),
              why="2P CHALLENGE: its rules screen shown from the title menu, not again in the game")
    rom.write(0x1294, (tb + 8).to_bytes(4, "big"), expect=prev_vbl.to_bytes(4, "big"),
              why="vblank: the title menu's colours (its sprites)")

    # --- The default best times' initials: SNK on all four (the console / standard MVS) -------------------------
    # At power-on the game fills each empty record (a time word, three initials, 0xFF): practice and professional
    # "---", novice "ABC", expert "SNK". Each course's fill starts with tst.b <initials>; bne <skip>. That test
    # becomes a jsr: with the Plus on, an empty record gets SNK first - then the test, now not zero, skips the
    # original fill. The cabinet keeps its own defaults.
    for rec, site in ((0x10E31C, 0x33E2), (0x10E322, 0x3414), (0x10E328, 0x3446), (0x10E32E, 0x3478)):
        test = bytes.fromhex("4A39") + (rec + 2).to_bytes(4, "big")
        snk = rom.place_code(f"""
    tst.b 0x{PLUS_OFF:X}
    bne.s 1f
    tst.b 0x{rec + 2:X}
    bne.s 1f
    move.w #0,0x{rec:X}
    move.b #0x53,0x{rec + 2:X}
    move.b #0x4E,0x{rec + 3:X}
    move.b #0x4B,0x{rec + 4:X}
    move.b #0xFF,0x{rec + 5:X}
1:  tst.b 0x{rec + 2:X}
    rts
""", why="the default records: SNK")
        rom.write(site, bytes.fromhex("4EB9") + snk.to_bytes(4, "big"), expect=test,
                  why="the default records' initials: SNK (the Plus)")

    # --- Initials entry: one joystick press = one letter (the console / standard MVS) ---------------------------
    # The entry turns the stick's virtual-trackball movement (1 px a frame at first) into a letter every 16, and
    # keeps what's left over (0x10A8AC): a short tap could stop short, so the next press only finished the step -
    # "sometimes it takes two presses" (the user, 2026-12-10). With the Plus on: the BIOS's P1 repeat byte
    # (0x10FD98: a new press, then auto-repeat while held) gives exactly one letter a press, nothing left over.
    # Patch 330's jsr at 0xA7CE is re-pointed here (the cabinet: as before, its X movement reversed).
    old330 = int.from_bytes(rom.data[0xA7CE + 2:0xA7CE + 6], "big")
    letter = rom.place_code(f"""
    tst.b 0x{PLUS_OFF:X}
    bne.s 9f
    moveq #0,%d0
    clr.w 0x10A8AC                      | nothing left over
    btst #3,0x10FD98                    | Right: the next letter
    beq.s 1f
    moveq #16,%d0
1:  btst #2,0x10FD98                    | Left: the one before
    beq.s 2f
    moveq #-16,%d0
2:  rts
9:  move.w 0x10A7CE,%d0
    neg.w %d0
    rts
""", why="initials entry: one press, one letter")
    rom.write(0xA7CE + 2, letter.to_bytes(4, "big"), expect=old330.to_bytes(4, "big"),
              why="initials entry: one press = one letter (the Plus)")

    # --- BABY: no time at a course's end, and no record (the user, 2026-12-10) ----------------------------------
    # BABY has no clock (patch 240), yet each course's finish kept the time played (0x10A812) as the results table's
    # time (0x10A816 + 2 x course) and as the course's record if faster (0x10E31C + 6 x course, with the initials
    # entry: 0x108082's bit). With the Plus on and BABY: the time kept is 0 - the table's drawer (0x18296) then
    # shows dashes, its own "no time" - and the record's compare is skipped (no COURSE RECORD, no initials).
    DIFF240 = 0x10EC26                  # patch 240's: the difficulty minus MVS (BABY = -2)
    for course, (site, after) in enumerate(((0x2010E, 0x2013A), (0x202F0, 0x20318), (0x207CA, 0x207F2),
                                            (0x20C86, 0x20CAE))):
        rec = 0x10E31C + 6 * course
        test = bytes.fromhex("4A79") + rec.to_bytes(4, "big")
        assert rom.data[after:after + 4] == bytes.fromhex("303C800A"), "course %d's finish" % course
        baby = rom.place_code(f"""
    tst.b 0x{PLUS_OFF:X}
    bne.s 1f
    cmpi.b #0xFE,0x{DIFF240:X}
    bne.s 1f
    clr.w 0x{0x10A816 + 2 * course:X}   | BABY: no time
    addi.l #{after - site - 6},(%sp)    | and no record
    rts
1:  tst.w 0x{rec:X}
    rts
""", why="BABY: no time, no record")
        rom.write(site, jsr(baby), expect=test, why="BABY: no time at the course's end, no record (the Plus)")

    # --- TIME TRIAL: the course select's wallpaper (and the other blue-wallpaper screens of a time trial) pink ---
    # (the user, 2026-12-10). The wallpaper's builder queues its colours for palette 16 (0x1B444: jsr 0x1F9A, from
    # 0x4800C + the set's offset, into the queue's buffer at 0x102AEC + 0x200). In a time trial (patch 340's TT),
    # the blue set (1) is overwritten there with the pink as soon as it's queued.
    TT_RAM = 0x10ED10
    PINK = PINK_A                                           # (the same colours as the rules screen's, above)
    pinkq = rom.place_code(f"""
    jsr 0x1F9A
    tst.b 0x{PLUS_OFF:X}
    bne.s 9f
    tst.b 0x{TT_RAM:X}
    beq.s 9f
    cmpi.w #1,0x108072                  | the blue set (the course select's)
    bne.s 9f
    movem.l %d0/%a0-%a1,-(%sp)
    lea pink(%pc),%a0
    lea 0x{0x102AEC + 0x200:X},%a1
    moveq #7,%d0
1:  move.l (%a0)+,(%a1)+
    dbf %d0,1b
    movem.l (%sp)+,%d0/%a0-%a1
9:  rts
pink: .word {", ".join("0x%04X" % c for c in PINK)}
""", why="TIME TRIAL: the wallpaper pink")
    rom.write(0x1B444, jsr(pinkq), expect=bytes.fromhex("4EB900001F9A"), why="TIME TRIAL: the wallpaper pink")

    # --- TIME TRIAL step 2: the clock (the user's picks, 2026-12-10: layout A) ----------------------------------
    # In a time trial (TT = 1) the course's clock counts up: TT_T, frames, cleared at the course's set-up (step 28),
    # counted in play (step 36, no screen change). The game's own clock (0x10A856 seconds / 858 tenths, counting
    # down in 0x13BE8) is held at 99.9 so it never runs out - until 5:00, when it's set to 0: the game's own time
    # over follows (the announcer and all). The drawing: the vblank's clock call (0x3908, while 0x10A860 isn't -1 -
    # kept 0 here each frame) draws, in the countdown and play, the box three columns wider to the left (columns
    # 27-37, rows 3-7) with M:SS and the tenths: the game's big digits (table 0x1447A, 2 x 3 tiles), its small ones
    # (0x14466, 2 x 2) and a colon column (2 new tiles).
    TT_T = 0x10ED22                     # (spare RAM, word) the time trial's time, frames
    LIMIT = 5 * 60 * 60                 # 5:00
    FLASH = 0x10ED26                    # (spare RAM, word) a zap's flash: frames left
    COOL = 0x10ED4A                     # (spare RAM, word) after a zap's 5 s: frames before the next can cost
    TTB = 0x10ED60                      # (spare RAM) the time trial's records: 4 courses x 16 bytes (see the results)
    OLD = 0x10EDA0                      # (spare RAM) 16 bytes: the course's record before this run
    CUR_SPL = 0x10EDB0                  # (spare RAM) 3 words: this run's checkpoints
    CUR_ZAPS = 0x10EDB6                 # (spare RAM) word: this run's zaps
    PREV_ZONE = 0x10EDB8                # (spare RAM) word: checkpoints reached
    PUSH_KEEP = 0x10EDC0                # (spare RAM) byte: a squeeze's restart from the checkpoint keeps the clock
    FLASH_PAL = 10                      # the flash's palette (not used by the text or the sprites in play)
    big = [rom.u16(0x1447A + 2 * d) for d in range(10)]
    small = [rom.u16(0x14466 + 2 * d) for d in range(10)]
    lit = rom.fix_tile(big[8] & 0xFFF)[5][2]            # a lit segment's colour
    # the colon: a column of its own (only 3 fix tiles were left), its dots on the big 1's unlit left column
    blank1 = big[1] & 0xFFF                             # rows 0-2: tiles blank1, +16, +32
    colon = [big[1] + 16]
    for r, ys in ((0, (6, 7)), (2, (0, 1))):
        px = [row[:] for row in rom.fix_tile(blank1 + 16 * r)]
        for y in ys:
            px[y][3] = px[y][4] = lit
        colon.insert(r, 0x1000 | rom.add_fix_tile(px, why="TIME TRIAL clock: the colon"))
    # the top bar: the game's two raised panels (6DD8-6DD9 left, 6DDA-6DDB right), stretched with a plain middle
    # piece (a new tile: the bar without the panels' ends - repeating 6DD9 / 6DDA showed a join every 8 px, the user
    # 2026-12-10). The last free fix tile.
    bar = [[0xE] * 8, [0xF] * 8] + [[0xA] * 8 for _ in range(5)] + [[0x8] * 8]
    plain = 0x6000 | rom.add_fix_tile(bar, why="TIME TRIAL clock: the top bar's plain middle")
    top = [0x6DD8, plain, plain, 0x6DD9, 0x6DDC, 0x6DDD, 0x6DDE, 0x6DDF, 0x6DDA, plain, 0x6DDB]
    bottom = [0x6DE8] + [0x6DE9] * 9 + [0x6DEA]
    prev_main = rom.u32(0x1068)
    prev_draw = rom.u32(0x3908 + 2)
    prev_end = rom.u32(0x133A + 2)
    w = lambda v: ", ".join("0x%04X" % x for x in v)
    clk = rom.place_code(f"""
    bra.w clk_main                      | +0 the main loop's chain
    bra.w clk_draw                      | +4 the vblank's clock call
    bra.w clk_vbl                       | +8 the vblank's end (0x133A): drawn there too - after the text scripts
                                        | (the countdown blinks the game's own box with them)
clk_vbl:
    tst.b 0x{0x10FD82:X}
    bne.w 9f
    tst.w 0x10A880                      | the main loop is building the sprites (a long frame: its VRAM writes cut
    bne.w 9f                            | into) - or loading (0x10A87E): no VRAM work now, as the game's own vblank
    tst.w 0x10A87E                      | (moving the VRAM address mid-build put sprite pieces in the fix layer's
    bne.w 9f                            | column 38, and stray sprites, the user 2026-12-13)
    cmpi.b #1,0x{TT_RAM:X}
    bne.w 9f
    cmpi.w #8,0x102960
    bne.w 9f
    move.l %a0,-(%sp)
    lea 0x3C0000,%a0
    move.w #0x{0x7000 + 37 * 32 + 3:X},(%a0)      | the box's top right: there (the clock is up) or blanked
    nop
    nop
    cmpi.w #0x6DDB,2(%a0)
    beq.s 2f
    cmpi.w #0x00FF,2(%a0)               | blanked (the countdown's blink): our columns too, if ours are there
    bne.w 8f
    move.w #0x{0x7000 + 27 * 32 + 3:X},(%a0)
    nop
    nop
    cmpi.w #0x6DD8,2(%a0)
    bne.w 8f
    movem.l %d0-%d1,-(%sp)
    move.w #1,4(%a0)
    move.w #0x{0x7000 + 27 * 32 + 3:X},%d1
    moveq #2,%d0                        | columns 27-29, rows 3-7
3:  move.w %d1,(%a0)
    nop
    move.w #0x00FF,2(%a0)
    nop
    move.w #0x00FF,2(%a0)
    nop
    move.w #0x00FF,2(%a0)
    nop
    move.w #0x00FF,2(%a0)
    nop
    move.w #0x00FF,2(%a0)
    addi.w #32,%d1
    dbf %d0,3b
    movem.l (%sp)+,%d0-%d1
8:  move.l (%sp)+,%a0
    bra.w 9f
2:  move.l (%sp)+,%a0
    bsr.w 1f
9:  jmp 0x{prev_end:X}
1:  movem.l %d0-%d6/%a0-%a3,-(%sp)
    bra.w clk_body

clk_main:
    tst.b 0x{0x10FD82:X}
    bne.w 9f
    cmpi.b #1,0x{TT_RAM:X}
    bne.w 9f
    cmpi.w #8,0x102960
    bne.w 9f
    move.w 0x10806C,%d0
    cmpi.w #28,%d0                      | a course's set-up: from 0
    bne.s 1f
    clr.w 0x{FLASH:X}
    tst.b 0x{PUSH_KEEP:X}               | (after a squeeze: the run goes on)
    bne.s 1f
    clr.w 0x{TT_T:X}
    clr.l 0x{CUR_SPL:X}                 | (the results screen's: this run's checkpoints and zaps)
    clr.l 0x{CUR_SPL + 4:X}
    clr.w 0x{PREV_ZONE:X}
1:  cmpi.w #32,%d0
    beq.w 4f
    cmpi.w #36,%d0
    bne.w 9f
    tst.w 0x10806E
    bne.w 4f
    tst.w 0x{FLASH:X}
    beq.s 6f
    subq.w #1,0x{FLASH:X}
6:  tst.w 0x{COOL:X}
    beq.s 7f
    subq.w #1,0x{COOL:X}
7:  clr.b 0x{PUSH_KEEP:X}
    move.l 0x10E710,0x10E714            | the rod's places, this frame and last (the push's HIST)
    move.w 0x108EAE,0x10E710
    move.w 0x108EB0,0x10E712
    movem.l %d1-%d3/%a0-%a2,-(%sp)      | every listed thing's place (TRACK, 0x10E790: the push finds what moved
    lea 0x10E790,%a0                    | onto the rod), and last frame's (0x10E6A0: this runs between the things'
    lea 0x10E6A0,%a1                    | moves and the touch test)
    moveq #24,%d1
69: move.l (%a0)+,(%a1)+
    dbf %d1,69b
    lea 0x109804,%a0
    lea 0x10E790,%a1
    moveq #11,%d1
70: move.l (%a0)+,%d0
    bmi.w 72f
    movea.l %d0,%a2
    move.w 2(%a2),%d2                   | (its type)
    move.w (%a2),%d0
    move.w %d0,(%a1)+
    lsl.w #7,%d0
    lea 0x100000,%a2
    adda.w %d0,%a2
    move.l 12(%a2),(%a1)+
    move.w 8(%a2),(%a1)+                | (its animation's frame: a windmill turns in place)
    move.w -8(%a1),%d0                  | a windmill's turn, learnt (SPIN, by object: 1 clockwise, -1 not): its
    cmp.w -0xF8(%a1),%d0                | frame (0-0x7C) against last frame's, the same thing in the same place
    bne.s 71f
    move.w -2(%a1),%d0
    sub.w -0xF2(%a1),%d0
    andi.w #0x7F,%d0
    beq.s 71f
    moveq #1,%d3                        | up: clockwise (practice's) - type 0x15 reads its frame backwards
    cmpi.w #0x40,%d0
    bcs.s 73f
    moveq #-1,%d3
73: cmpi.w #0x15,%d2
    bne.s 74f
    neg.b %d3
74: move.w -8(%a1),%d0
    andi.w #0xFF,%d0
    lea 0x10E820,%a2
    move.b %d3,0(%a2,%d0.w)
71: dbf %d1,70b
72: move.w #-1,(%a1)
    movem.l (%sp)+,%d1-%d3/%a0-%a2
    jsr 0x00FEDCBA                      | (the shape tracker - placed later, patched in: each thing's outline's move)
    clr.w 0x108EC6                      | no invincible spell after a touch (the walls skipped: the rod got through)
    tst.w 0x10E9E0                      | (the push's AREA9: its frames left)
    beq.s 74f
    subq.w #1,0x10E9E0
74:
    tst.w 0x{COOL:X}                    | the touch's blink (0x108EC4 = 1): the game ends it when 0x108EC6 runs
    bne.s 73f                           | out - cleared here, it never did (it blinked on for good): over with
    cmpi.w #1,0x108EC4                  | the zap's 2 s (COOL)
    bne.s 73f
    clr.w 0x108EC4
73:
    move.w 0x108088,%d0                 | a checkpoint reached (the zone up): its time, for the results
    cmp.w 0x{PREV_ZONE:X},%d0
    bls.s 71f
    move.w %d0,0x{PREV_ZONE:X}
    cmpi.w #3,%d0
    bhi.s 71f
    add.w %d0,%d0
    lea 0x{CUR_SPL - 2:X},%a0
    move.w 0x{TT_T:X},(%a0,%d0.w)
71:
    cmpi.w #{LIMIT},0x{TT_T:X}
    bcc.w 3f
    move.w 0x10A852,%d0                 | a checkpoint (its timer 300 -> 0, then -60 -> 0 the go): stopped as the
    bgt.s 5f                            | game's own clock is (0x13C16) - until the traffic light's go
    cmpi.w #-30,%d0
    ble.s 5f
    addq.w #1,0x{TT_T:X}
    move.w 0x{TT_T:X},0x10A812          | the course's time, as the goal shows and keeps it: the clock's (plus
    addq.w #5,0x10A812                  | the 6 frames the results' drawer 0x18296 takes off, less the frame the
    bra.s 8f                            | game's own count adds as its clock runs, 0x13C2C)
5:  move.w 0x{TT_T:X},0x10A812
    addq.w #6,0x10A812
8:  move.w #99,0x10A856                 | the game's own clock held up
    move.w #9,0x10A858
    bra.w 4f
3:  clr.w 0x10A856                      | 5:00: the game's own time over
    clr.w 0x10A858
4:  clr.l 0x10A860                      | the clock drawn each frame (clk_draw)
9:  jmp 0x{prev_main:X}

clk_draw:
    tst.b 0x{0x10FD82:X}
    bne.w 8f
    cmpi.b #1,0x{TT_RAM:X}
    bne.w 8f
    cmpi.w #36,0x10806C
    beq.w 1f
    cmpi.w #32,0x10806C
    beq.w 1f
8:  jmp 0x{prev_draw:X}
1:  movem.l %d0-%d6/%a0-%a3,-(%sp)
clk_body:
    moveq #0,%d6                        | a zap's flash: the digits in palette 10 (yellow) - 6 frames on, 6 off
    move.w 0x{FLASH:X},%d0
    beq.s 0f
    divu #6,%d0
    btst #0,%d0
    bne.s 0f
    move.w #0x{(1 ^ FLASH_PAL) << 12:X},%d6    | (palette 1 -> 10)
0:  moveq #0,%d0                        | d1 = M, d2 = S tens, d3 = S units, d4 = tenths
    move.w 0x{TT_T:X},%d0
    divu #60,%d0                        | seconds, frames left over
    move.l %d0,%d4
    swap %d4
    andi.l #0xFFFF,%d4
    divu #6,%d4
    andi.l #0xFFFF,%d0
    divu #60,%d0
    move.w %d0,%d1
    cmpi.w #5,%d1
    bls.s 2f
    moveq #5,%d1
2:  swap %d0
    andi.l #0xFFFF,%d0
    divu #10,%d0
    move.w %d0,%d2
    swap %d0
    move.w %d0,%d3
    add.w %d1,%d1                       | (word tables)
    add.w %d2,%d2
    add.w %d3,%d3
    add.w %d4,%d4
    lea big(%pc),%a1
    lea small(%pc),%a2
    lea colon(%pc),%a3
    lea 0x3C0000,%a0
    move.w #32,4(%a0)                   | across a row
    move.w #0x{0x7000 + 27 * 32 + 3:X},(%a0)
    lea top(%pc),%a3
    moveq #10,%d0
3:  move.w (%a3)+,2(%a0)
    dbf %d0,3b
    moveq #0,%d5                        | the digits' rows 0-2 (fix rows 4-6)
4:  move.w #0x{0x7000 + 27 * 32 + 4:X},%d0
    add.w %d5,%d0
    move.w %d0,(%a0)
    move.w #0x6DEB,2(%a0)
    move.w %d5,%d0                      | the minute
    lsl.w #4,%d0
    add.w (%a1,%d1.w),%d0
    eor.w %d6,%d0                       | (a zap's flash: palette 10, yellow)
    move.w %d0,2(%a0)
    addq.w #1,%d0
    move.w %d0,2(%a0)
    lea colon(%pc),%a3                  | the colon's column
    move.w %d5,%d0
    add.w %d0,%d0
    move.w (%a3,%d0.w),%d0
    eor.w %d6,%d0
    move.w %d0,2(%a0)
  move.w %d5,%d0                      | the seconds' tens
    lsl.w #4,%d0
    add.w (%a1,%d2.w),%d0
    eor.w %d6,%d0                       | (a zap's flash: palette 10, yellow)
    move.w %d0,2(%a0)
    addq.w #1,%d0
    move.w %d0,2(%a0)
    move.w %d5,%d0                      | the units
    lsl.w #4,%d0
    add.w (%a1,%d3.w),%d0
    eor.w %d6,%d0                       | (a zap's flash: palette 10, yellow)
    move.w %d0,2(%a0)
    addq.w #1,%d0
    move.w %d0,2(%a0)
    tst.w %d5                           | the tenths (rows 1-2)
    bne.s 7f
    move.w #0x0020,2(%a0)
    nop
    move.w #0x0020,2(%a0)
    bra.s 71f
7:  move.w %d5,%d0
    subq.w #1,%d0
    lsl.w #4,%d0
    add.w (%a2,%d4.w),%d0
    eor.w %d6,%d0                       | (a zap's flash: palette 10, yellow)
    move.w %d0,2(%a0)
    addq.w #1,%d0
    move.w %d0,2(%a0)
71: move.w #0x6DEC,2(%a0)
    addq.w #1,%d5
    cmpi.w #3,%d5
    bcs.w 4b
    move.w #0x{0x7000 + 27 * 32 + 7:X},(%a0)
    lea bottom(%pc),%a3
    moveq #10,%d0
72: move.w (%a3)+,2(%a0)
    dbf %d0,72b
    move.w #1,4(%a0)
    movem.l (%sp)+,%d0-%d6/%a0-%a3
    rts

big: .word {w(big)}
small: .word {w(small)}
colon: .word {w(colon)}
top: .word {w(top)}
bottom: .word {w(bottom)}
""", why="TIME TRIAL: the clock counts up, M:SS and tenths, a 5:00 limit")
    rom.write(0x1068, (clk).to_bytes(4, "big"), expect=prev_main.to_bytes(4, "big"),
              why="main loop: the time trial's clock")
    rom.write(0x133A + 2, (clk + 8).to_bytes(4, "big"), expect=prev_end.to_bytes(4, "big"),
              why="the vblank's end: the time trial's clock")
    rom.write(0x3908 + 2, (clk + 4).to_bytes(4, "big"), expect=prev_draw.to_bytes(4, "big"),
              why="the vblank's clock call: the time trial's")

    # --- TIME TRIAL: a zap = 5 seconds on the clock, not a try (the user's design, 2026-12-10) ----------------------
    # Every course takes a touch the practice way (the four wall checks: Z set = push the rod back to where it just
    # was, the shock sound, 120 frames' grace): 5 s added, the touches kept from running out, and the clock's digits
    # flash yellow for a second (FLASH frames: 6 on, 6 off). The yellow is palette 10 (a copy of 8, used by nothing
    # in play): written at the vblank's start while a time trial plays, the game's own put back after.
    PENALTY = 5 * 60                    # frames added per zap (5 s)
    FLASH_LEN = 60                      # the flash's length in frames (1 s)
    COOL_LEN = 120                      # frames after a zap when touches push back at no cost (2 s, as the game's
                                        # own spell after a touch - but walls still hold)
    PAL_SAVED = 0x10ED28                # (spare RAM) palette 10 saved (byte), its 16 colours at 0x10ED2A
    PAL_SAVE = 0x10ED2A
    TOUCHES = 0x108090
    WALL_SITES = [0x4994, 0x4C60, 0x4E1C, 0x5010]   # jsr <the earlier patches' checks>; beq.s (Z set = push back)

    def ng(r, g, b):                    # 0-31 each -> a colour word
        return (r & 1) << 14 | (g & 1) << 13 | (b & 1) << 12 | (r >> 1) << 8 | (g >> 1) << 4 | (b >> 1)

    def rgb(c):
        return ((c >> 8) & 15) << 1 | (c >> 14) & 1, ((c >> 4) & 15) << 1 | (c >> 13) & 1, (c & 15) << 1 | (c >> 12) & 1
    PAL1 = [0x0000, 0x4900, 0x4A00, 0x4B00, 0x4C00, 0x4D00, 0x4E30, 0x6E40, 0x4F60, 0x6F70, 0x6F90, 0x4FB0, 0x4FD0,
            0x6FE7, 0x7FFF, 0x7000]     # the clock digits' palette 1 in play (red -> orange -> yellow -> white)
    yellow = [0] + [ng(r, max(g, min(31, r * 9 // 10)), b) for r, g, b in map(rgb, PAL1[1:])]
    for site in WALL_SITES:
        assert rom.data[site:site + 2] == b"\x4E\xB9" and rom.data[site + 6:site + 8] == b"\x67\x2C", "wall site?"
    wall_prev = [rom.u32(site + 2) for site in WALL_SITES]
    prev_vs = rom.u32(0x1294)
    # Moving obstacles as moving walls (the user, 2026-12-13: "if you are in the path of a moving piston and stand
    # still, it pushes you along and you can never clip into it"). The touch test (0x17590) compares the rod's hit
    # boxes with those of the things on the touch list (0x109804), at their positions (object +12 / +14: for the rod,
    # the same numbers as 0x108EA6 / AA). On a time trial's touch the rod is tried where it just was (0x108EAE / B0:
    # the game's push back); if what it touches moved there (clk_main keeps every listed thing's place, TRACK), it is
    # carried along by that thing's move (1-3 times it), and if that's blocked (a piston pressing it on a wall), put
    # out to the side, across the move, PUSH_SIDE px at a time. The walls aren't on the touch list: they're pixels
    # (0x38480, the test at the sites 0x4E1C / 0x5010) and the area list's "push back" areas (0x10A364, action 9) -
    # a spot is tested against those too, and so is the way out to the side every PUSH_SIDE px (the rod is 24 px
    # across: no wall slips by) - never through a wall (the user, 2026-12-13). A test costs ~1/15 of a frame (up to 25
    # hit box pairs a thing): at most PUSH_TESTS a push. Nowhere to go: it stays put (the piston over it a moment, a
    # zap) and no new search for SQZ_LEN frames. Nothing moving there (a stray overlap): the nearest free spot of a
    # few around (PUSH_RADII).
    PUSH_SIDE = 8                       # px a step, out to the side
    PUSH_SIDES = 7                      # steps out to the side at most (7 x 8 = 56: past a piston's half width)
    PUSH_AWAY = [2, 4, 6, 8, 12, 16]    # px away from a wall's touch (a windmill in the walls), each way tried
    PUSH_RADII = [1, 2, 4, 8, 16]       # the stray overlap's spots, px from where it was (8 directions each)
    PUSH_TESTS = 48                     # tests a push may make (then: squeezed; a spot costs 2: the things, the walls)
    SQZ_LEN = 8                         # frames without a new search after a squeeze
    dirs = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, 1), (1, -1), (-1, -1)]
    PUSH_NEAR = 0x10E920                # (spare RAM, 52 bytes; after SPIN) the touch list's things near the rod: the tests'
    PUSH_SAVE = 0x10E960                # (spare RAM, 52 bytes) the touch list while testl tests a part of it
    RODBOX = 0x10E998                   # (spare RAM, 4 words) the rod's boxes' outline: x from, to, y from, to
    GENERIC = 0                         # the touch types whose test is the plain boxes' (0x1769A), a bit each
    for t in range(32):
        a = 0x175F2 + 4 * t
        if rom.u16(a) != 0x6000:
            break
        if a + 2 + rom.u16(a + 2) == 0x1769A:
            GENERIC |= 1 << t
    AREA9_AGE, AREA9_LIFE = 0x10E9E0, 16   # (spare RAM, word) frames AREA9 is good for (clk_main counts down), how many
    NEARIDX = 0x10E774                  # (spare RAM, 12 bytes) PUSH_NEAR's things' places in PUSH_ALL
    AREA9, AREA9_MAX = 0x10E9A0, 15     # (spare RAM, 64 bytes) the push-back areas' places in the area list, 0 ends (1: too many)
    TOUCHED = 0x10E954                  # (spare RAM, word; after PUSH_NEAR) the things touching where the rod was, a bit by list place
    NEAR_PAD = 40                       # px around a box thing's boxes' outline: nearer, it's tested
    PUSH_NEAR_PX = 256                  # px (across and down): a thing farther from the rod isn't tested (the windmills' blades reach ~110)
    PUSH_ALL, PUSH_MAX = 0x10E740, 12   # (spare RAM; not 0x10E380 = LEFT) the touch list, saved (longer: no push)
    BUDGET, SQZ, TURN = 0x10E780, 0x10E782, 0x10E784   # (spare RAM) tests left, squeeze frames left (words); a turning pusher (byte)
    HIST = 0x10E710                     # (spare RAM, 8 bytes) the rod's place (0x108EAE / B0) at clk_main this frame and last
    TRACK, TRACK_OLD = 0x10E790, 0x10E6A0   # (spare RAM, 100 bytes each; past the pause box's save, 0x10E69A) the listed things' places (object, x, y, frame; -1 ends): clk_main's, last frame's
    SPIN = 0x10E820                     # (spare RAM, 256 bytes, by object) a windmill's turn: 1 clockwise, -1 anticlockwise, 0 not seen yet
    HUB_DX, HUB_DY = -12, -12           # a turning thing's hub (type 1: practice's windmill - 0x205C tests its 3 spoke lines through its place against the rod's place + 12), in the rod's terms
    OUTL, SHMOV = 0x10EB60, 0x10EBC0   # (spare RAM past patch 020's pause box save, 96 + 48 bytes) the listed things'
                                        # box outlines (x from, to, y from, to; -0x8000 none) and their outlines' last move (x, y)
    CARRY_MAX = 24                      # px a carry may move the rod at most (its size: a wall between would touch it there)
    SHAPE_WRAP = 40                     # px: a bigger jump of an outline in a frame is its animation starting over, not a move
    PUSH_WRAP = 8                       # px: a bigger move in a frame is a wrap (slot reels), not a move
    PUSH_OUT = 4                        # steps of PUSH_SIDE out from a windmill's hub at most, when pinned (then out and back, then back through the blade)
    PUSH_TURN = 3                       # px a carry step along a turn (the windmill turns 60 degrees in ~108 frames: clockwise)
    push_tab = ", ".join("%d, %d" % (r * dx, r * dy) for r in PUSH_RADII for dx, dy in dirs)
    push = rom.place_code(f"""
    movem.l %d1-%d7/%a0-%a6,-(%sp)      | out: d0 = 0 placed (or as it was), 1 squeezed (nowhere to go)
    lea 0x108000,%a5
    move.w 0x108EA4,%d0                 | the rod's object
    lsl.w #7,%d0
    lea 0x100000,%a3
    adda.w %d0,%a3
    move.l 0x108B7A,-(%sp)              | (the touch point: kept for the sparks)
    tst.w 0x{SQZ:X}                     | just squeezed: no new search yet
    beq.s 0f
    subq.w #1,0x{SQZ:X}
    moveq #1,%d0
    bra.w 91f
0:  move.w #{PUSH_TESTS},0x{BUDGET:X}
    clr.b 0x{TURN:X}
    tst.w 0x{AREA9_AGE:X}               | the area list's push-back areas (action 9), every AREA9_LIFE frames
    bne.s a9_d                          | (AREA9: testw read the whole list, ~50 areas, each time)
    move.w #{AREA9_LIFE},0x{AREA9_AGE:X}
    lea 0x10A364,%a0
    lea 0x{AREA9:X},%a1
    moveq #{AREA9_MAX - 1},%d0
a9_b:
    tst.w (%a0)
    bmi.s a9_e
    move.w 14(%a0),%d1
    bmi.s a9_x
    andi.w #0x7FFC,%d1
    cmpi.w #36,%d1
    bne.s a9_x
    move.l %a0,(%a1)+
    subq.w #1,%d0
    bpl.s a9_x
    moveq #1,%d0                        | (too many: the whole list)
    move.l %d0,0x{AREA9:X}
    bra.s a9_d
a9_x:
    lea 16(%a0),%a0
    bra.s a9_b
a9_e:
    clr.l (%a1)
a9_d:
    move.w 0x108EAE,%d6                 | where it just was (before this frame's move)
    move.w 0x108EB0,%d7
    lea 0x109804,%a0                    | the touch list, saved (too long: the push back as before)
    lea 0x{PUSH_ALL:X},%a1
    moveq #{PUSH_MAX},%d0                | (PUSH_MAX things and the end: a list of exactly PUSH_MAX once went "too
0:  move.l (%a0)+,%d1                   | long" with no end copied, and the touch list was put back from that -
    move.l %d1,(%a1)+                   | past it, into whatever followed: professional's 12 things, a reset)
    bmi.s 1f
    dbf %d0,0b
    moveq #0,%d0                        | too long: the touch list as it was
    bra.w 91f
1:  lea 0x{PUSH_ALL:X},%a0              | the tests: only the things near (all of a list took long: expert's
    lea 0x{PUSH_NEAR:X},%a1             | crusher room, 9 things, ran at half speed while it pushed); NEARIDX
    lea 0x{NEARIDX:X},%a2               | their places in PUSH_ALL
    moveq #-1,%d2
64: addq.w #1,%d2
    move.l (%a0)+,%d1
    bmi.s 65f
    bsr.w near
    bne.s 64b
    move.l %d1,(%a1)+
    move.b %d2,(%a2)+
    bra.s 64b
65: move.l #-1,(%a1)
    lea 0x{PUSH_NEAR:X},%a0
    bsr.w setlist
    move.w 0x108EA6,%d0                 | where the player moved it, clear (the things and the walls): there - the
    move.w 0x108EAA,%d1                 | game's touch test runs a frame late, so after a push it touches again; a
    cmp.w %d6,%d0                       | push back would undo every move (stuck to expert's crushers)
    bne.s 2f
    cmp.w %d7,%d1
    beq.s 3f
2:  move.w %d0,12(%a3)
    move.w %d1,14(%a3)
    bsr.w test
    beq.w 80f
3:  move.w %d6,12(%a3)                  | where it was, clear now: there (the push back; the things only - held
    move.w %d7,14(%a3)                  | against a wall, it may touch it there). Each near thing alone, once
    lea 0x{PUSH_NEAR:X},%a2             | (TOUCHED: which, by PUSH_ALL place - the search below asks again; a
    lea 0x{NEARIDX:X},%a4               | thing's test costs ~5000 cycles)
    moveq #0,%d5
60: move.l (%a2)+,%d1
    bmi.s 62f
    move.b (%a4)+,%d4
    move.l %d1,0x109804
    move.l #-1,0x109808
    bsr.w testl
    beq.s 60b
    bset %d4,%d5
    bra.s 60b
62: move.w %d5,0x{TOUCHED:X}
    lea 0x{PUSH_NEAR:X},%a0
    bsr.w setlist
    tst.w 0x{TOUCHED:X}
    beq.w 80f
    lea 0x{PUSH_ALL:X},%a2              | what moved onto it there
    lea 0x{TRACK_OLD:X},%a4
2:  move.l (%a2)+,%d1
    bmi.w 30f
    move.l %a2,%d4                      | (only what touched where it was: TOUCHED)
    subi.l #0x{PUSH_ALL + 4:X},%d4
    lsr.w #2,%d4
    move.w 0x{TOUCHED:X},%d5
    btst %d4,%d5
    beq.w 3f
    move.w (%a4),%d0
    bmi.w 30f
    movea.l %d1,%a0
    cmp.w (%a0),%d0
    bne.w 3f
    lsl.w #7,%d0
    lea 0x100000,%a0
    adda.w %d0,%a0
    move.w 12(%a0),%d2                  | its move: d2, d3
    sub.w 2(%a4),%d2
    move.w 14(%a0),%d3
    sub.w 4(%a4),%d3
    move.w %d2,%d4                      | a jump of PUSH_WRAP px or more: a wrap (novice's slot reels slide 1/2 px
    bsr.w wrap                          | a frame, then jump back 13 px as their frame moves on): not a move - the
                                        | nearest free spot then (their boxes shift a little as the frame changes)
    move.w %d4,%d2
    move.w %d3,%d4
    bsr.w wrap
    move.w %d4,%d3
    move.w %d2,%d0
    or.w %d3,%d0
    bne.w 33f
    move.l %a2,%d4                      | not moved, but its boxes did (expert's piston and arm: in place, their
    subi.l #0x{PUSH_ALL + 4:X},%d4      | boxes change with the frame - SHMOV, the shape tracker's)
    lea 0x{SHMOV:X},%a1
    move.w 0(%a1,%d4.w),%d2
    move.w 2(%a1,%d4.w),%d3
    move.w %d2,%d0
    or.w %d3,%d0
    bne.w 33f
    movea.l %d1,%a1                     | not moved, but turning (a windmill - types 1 and 6, and 0x15 its
    move.w 2(%a1),%d0                   | mirror image; its frame changes only every 3-4 frames, so always):
    cmpi.w #1,%d0                       | along the turn, at the rod
    beq.s 36f
    cmpi.w #6,%d0
    beq.s 36f
    cmpi.w #0x15,%d0
    bne.w 3f
36: move.w (%a4),%d4                    | which way (SPIN, learnt by clk_main; not yet: 0x15 the other way)
    andi.w #0xFF,%d4
    lea 0x{SPIN:X},%a1
    move.b 0(%a1,%d4.w),%d4
    ext.w %d4
    bne.s 37f
    moveq #1,%d4
    cmpi.w #0x15,%d0
    bne.s 37f
    moveq #-1,%d4
37: movea.w %d4,%a1
    move.w %d6,%d4                      | (rx, ry) = the rod from the hub
    sub.w 12(%a0),%d4
    subi.w #{HUB_DX},%d4
    move.w %d7,%d5
    sub.w 14(%a0),%d5
    subi.w #{HUB_DY},%d5
    move.w %d4,%d0                      | n = |rx| + |ry|
    bpl.s 34f
    neg.w %d0
34: move.w %d5,%d2
    bpl.s 35f
    neg.w %d2
35: add.w %d2,%d0
    beq.w 3f
    move.w %d5,%d2                      | the move: (-ry, rx) x PUSH_TURN / n (clockwise, y down)
    neg.w %d2
    muls #{PUSH_TURN},%d2
    divs %d0,%d2
    move.w %d4,%d3
    muls #{PUSH_TURN},%d3
    divs %d0,%d3
    move.w %a1,%d0                      | (anticlockwise: the other way, TURN -1)
    bpl.s 59f
    neg.w %d2
    neg.w %d3
59: move.b %d0,0x{TURN:X}
33: move.l %a2,%d4                      | (it touched where the rod was: TOUCHED)
    subi.l #0x{PUSH_ALL + 4:X},%d4
    lsr.w #2,%d4
    move.w 0x{TOUCHED:X},%d5
    btst %d4,%d5
    bne.w 4f
3:  addq.l #8,%a4
    bra.w 2b
4:  lea 0x{PUSH_NEAR:X},%a0
    bsr.w setlist
    move.w 0x108EA6,%d4                 | carried: where the player moved it, + its move 1-3 times (sliding along
    move.w 0x108EAA,%d5                 | a crusher), then where it was, the same
    cmp.w %d6,%d4
    bne.s 41f
    cmp.w %d7,%d5
    beq.s 43f
41: moveq #1,%d1
42: bsr.w far                         | (k x the move past CARRY_MAX: not - the wall test is where it lands
    bne.s 43f                           | only; a piston's 18 px steps x 2 jumped expert's pipe, the user 2026-12-14)
    move.w %d2,%d0
    muls %d1,%d0
    add.w %d4,%d0
    move.w %d0,12(%a3)
    move.w %d3,%d0
    muls %d1,%d0
    add.w %d5,%d0
    move.w %d0,14(%a3)
    bsr.w test
    beq.w 80f
    addq.w #1,%d1
    cmpi.w #3,%d1
    bls.s 42b
43: moveq #1,%d1
5:  bsr.w far
    bne.s 44f
    move.w %d2,%d0
    muls %d1,%d0
    add.w %d6,%d0
    move.w %d0,12(%a3)
    move.w %d3,%d0
    muls %d1,%d0
    add.w %d7,%d0
    move.w %d0,14(%a3)
    bsr.w test
    beq.w 80f
    addq.w #1,%d1
    cmpi.w #3,%d1
    bls.s 5b
44:
    lea 0x{HIST:X},%a4                  | the game's touch test runs a frame late (on the rod object's place), so
    moveq #1,%d5                        | where it just was can be in the thing already (a reel's side, 3 px):
46: move.w (%a4)+,%d6                   | then from the frames before - the last places it tested free - carried
    move.w (%a4)+,%d7                   | by the move, 0-1 times
    cmp.w 0x108EAE,%d6
    bne.s 47f
    cmp.w 0x108EB0,%d7
    beq.s 48f
47: moveq #0,%d1
5:  bsr.w far                         | (k x the move past CARRY_MAX: not - it would jump a thin wall)
    bne.s 48f
    move.w %d2,%d0
    muls %d1,%d0
    add.w %d6,%d0
    move.w %d0,12(%a3)
    move.w %d3,%d0
    muls %d1,%d0
    add.w %d7,%d0
    move.w %d0,14(%a3)
    move.w 12(%a3),%d0                  | (only a spot ahead of the move from where it just was: a piston's head
    sub.w 0x108EAE,%d0                  | slamming 28 px down on the rod at the floor put it back up where it had
    muls %d2,%d0                        | been, through the head - the user 2026-12-14)
    move.w 14(%a3),%d4
    sub.w 0x108EB0,%d4
    muls %d3,%d4
    add.l %d4,%d0
    bmi.s 49f
    bsr.w test
    beq.w 80f
49: addq.w #1,%d1
    cmpi.w #1,%d1
    bls.s 5b
48: dbf %d5,46b
    move.w 0x108EAE,%d6                 | (back to where it just was)
    move.w 0x108EB0,%d7
    tst.b 0x{TURN:X}
    bne.w 38f
    move.w %d3,%d4                      | out to the side, across the move: (-sign dy, sign dx) x PUSH_SIDE,
    neg.w %d4                           | either side, nearest first
    bsr.w sign
    move.w %d4,%d0
    move.w %d2,%d4
    bsr.w sign
    move.w %d4,%d3
    move.w %d0,%d2
    muls #{PUSH_SIDE},%d2
    muls #{PUSH_SIDE},%d3
    st 0x{TURN + 1:X}
    moveq #{PUSH_SIDES},%d4
    bsr.w ray
    beq.w 80f
    bra.w 70f
38: clr.b 0x{TURN + 1:X}                | a spoke (a line out from the hub: along it there's no way out; by the
    move.w %d2,%d4                      | hub the spokes crowd): out from the hub, back through it (against the
    neg.w %d4                           | turn: it passes over the rod), then both
    bsr.w sign
    move.w %d4,-(%sp)                   | -T: (-sign dx, -sign dy)
    move.w %d3,%d4
    neg.w %d4
    bsr.w sign
    move.w %d4,-(%sp)
    move.w %d3,%d4                      | R (out): (sign dy, -sign dx) - the move is (-ry, rx)
    bsr.w sign
    move.w %d4,-(%sp)
    move.w %d2,%d4
    neg.w %d4
    bsr.w sign
    move.w %d4,-(%sp)                   | (sp): Ry, Rx, -Ty, -Tx
    tst.b 0x{TURN:X}                    | (anticlockwise: out is the other side of the move)
    bpl.s 58f
    neg.w (%sp)
    neg.w 2(%sp)
58:
    move.w 2(%sp),%d2
    move.w (%sp),%d3
    bsr.w ray8
    moveq #{PUSH_OUT},%d4
    bsr.w ray
    beq.w 39f
    move.w 2(%sp),%d2
    add.w 6(%sp),%d2
    move.w (%sp),%d3
    add.w 4(%sp),%d3
    move.w %d2,%d4
    bsr.w sign
    move.w %d4,%d2
    move.w %d3,%d4
    bsr.w sign
    move.w %d4,%d3
    bsr.w ray8
    moveq #5,%d4                        | (out and back: off a tip by a chamber's mouth)
    bsr.w ray
    beq.w 39f
    move.w 6(%sp),%d2
    move.w 4(%sp),%d3
    bsr.w ray8
    moveq #5,%d4
    bsr.w ray
39: lea 8(%sp),%sp                      | (keeps the flags)
    beq.w 80f
    bra.w 70f
30: lea 0x{PUSH_NEAR:X},%a0             | nothing listed moved onto it - a wall did (a windmill in the walls'
    bsr.w setlist                       | pixels: its tips sweep fast): away from where it touched (the touch
    move.w (%sp),%d0                    | point, 0x108B7A / 7C, the rod's middle at +12, +12), then 45 degrees
    bmi.w 32f                           | either way
    move.w 0x108EA6,%d4
    addi.w #4,%d4                       | (the point's x: a 16 px column's start, so its middle +8)
    sub.w %d0,%d4
    bsr.w sign
    move.w %d4,%d2
    move.w 0x108EAA,%d4
    addi.w #12,%d4
    sub.w 2(%sp),%d4
    bsr.w sign
    move.w %d4,%d3
    move.w %d2,%d0
    or.w %d3,%d0
    beq.w 32f
    bsr.w away
    beq.w 80f
    movem.w %d2-%d3,-(%sp)
    move.w %d2,%d4                      | turned one way: (sign(x - y), sign(x + y))
    sub.w %d3,%d4
    bsr.w sign
    move.w %d4,%d0
    move.w %d2,%d4
    add.w %d3,%d4
    bsr.w sign
    move.w %d4,%d3
    move.w %d0,%d2
    bsr.w away
    movem.w (%sp)+,%d2-%d3
    beq.w 80f
    move.w %d2,%d4                      | the other: (sign(x + y), sign(y - x))
    add.w %d3,%d4
    bsr.w sign
    move.w %d4,%d0
    move.w %d3,%d4
    sub.w %d2,%d4
    bsr.w sign
    move.w %d4,%d3
    move.w %d0,%d2
    bsr.w away
    beq.w 80f
    bra.w 70f
32: lea tab(%pc),%a4                    | (no touch point: the nearest free spot around)
    move.w #{len(PUSH_RADII) * 8 - 1},%d4
31: move.w %d6,%d0
    add.w (%a4)+,%d0
    move.w %d0,12(%a3)
    move.w %d7,%d0
    add.w (%a4)+,%d0
    move.w %d0,14(%a3)
    bsr.w test
    beq.w 80f
    dbf %d4,31b
70: move.w #{SQZ_LEN},0x{SQZ:X}         | squeezed: as it was
    moveq #1,%d0
    bra.w 90f
80: move.w 12(%a3),%d0                  | placed: the rod's place (and "previous" place) from now
    move.w 14(%a3),%d1
    move.w %d0,0x108EA6
    move.w %d1,0x108EAA
    move.w %d0,0x108EAE
    move.w %d1,0x108EB0
    moveq #0,%d0
90: move.l %d0,-(%sp)
    lea 0x{PUSH_ALL:X},%a0
    bsr.w setlist
    move.l (%sp)+,%d0
91: move.w 0x108EA6,12(%a3)
    move.w 0x108EAA,14(%a3)
    move.l (%sp)+,0x108B7A
    movem.l (%sp)+,%d1-%d7/%a0-%a6
    tst.w %d0
    rts
away:                                   | where it was + m x (d2, d3), m from awaytab; past 8 px the way there
    lea awaytab(%pc),%a1                | (its middle) clear of walls: Z set = placed
1:  move.w (%a1)+,%d1
    beq.s 9f
    moveq #1,%d5
    bsr.w side
    bsr.w test
    bne.s 1b
    cmpi.w #8,%d1
    bls.s 8f
    move.w %d1,-(%sp)
    lsr.w #1,%d1
    bsr.w side
    bsr.w testw
    movem.w (%sp)+,%d1                  | (keeps the flags)
    bne.s 1b
    bsr.w side
8:  moveq #0,%d0
    rts
9:  moveq #1,%d0
    rts
awaytab: .word {", ".join(str(m) for m in PUSH_AWAY)}, 0
ray8:                                   | (d2, d3) x PUSH_SIDE
    muls #{PUSH_SIDE},%d2
    muls #{PUSH_SIDE},%d3
    rts
ray:                                    | where it was + k x (d2, d3), k = 1 .. d4 (and - if TURN+1: either
    moveq #1,%d1                        | side, nearest first), the way there clear of walls: Z set = placed
1:  moveq #1,%d5
2:  bsr.w side
    bsr.w test
    bne.s 4f
    move.w %d1,-(%sp)                   | the way there: walls only (it may cross what pushes)
3:  subq.w #1,%d1
    beq.s 5f
    bsr.w side
    bsr.w testw
    beq.s 3b
    move.w (%sp)+,%d1
    bra.s 4f
5:  move.w (%sp)+,%d1
    bsr.w side
    moveq #0,%d0
    rts
4:  tst.b 0x{TURN + 1:X}
    beq.s 6f
    neg.w %d5
    bmi.s 2b
6:  addq.w #1,%d1
    cmp.w %d4,%d1
    bls.s 1b
    moveq #1,%d0
    rts
side:                                   | the rod at where it was + d1 x (d2, d3) x d5 (+-1)
    move.w %d2,%d0
    muls %d1,%d0
    muls %d5,%d0
    add.w %d6,%d0
    move.w %d0,12(%a3)
    move.w %d3,%d0
    muls %d1,%d0
    muls %d5,%d0
    add.w %d7,%d0
    move.w %d0,14(%a3)
    rts
far:                                    | d1 x the move (d2, d3), its longer side, past CARRY_MAX: Z clear
    movem.l %d0/%d4,-(%sp)
    move.w %d2,%d0
    bpl.s 1f
    neg.w %d0
1:  move.w %d3,%d4
    bpl.s 2f
    neg.w %d4
2:  cmp.w %d0,%d4
    ble.s 3f
    move.w %d4,%d0
3:  muls %d1,%d0
    cmpi.l #{CARRY_MAX},%d0
    bgt.s 4f
    moveq #0,%d0
    bra.s 5f
4:  moveq #1,%d0
5:  movem.l (%sp)+,%d0/%d4
    rts
wrap:                                   | d4: -PUSH_WRAP < d4 < PUSH_WRAP as it is, else 0 (a wrap: no telling)
    cmpi.w #{PUSH_WRAP},%d4
    bge.s 1f
    cmpi.w #-{PUSH_WRAP},%d4
    bgt.s 2f
1:  moveq #0,%d4
2:  rts
sign:                                   | d4 = -1, 0 or 1
    tst.w %d4
    beq.s 1f
    bmi.s 2f
    moveq #1,%d4
    rts
2:  moveq #-1,%d4
1:  rts
near:                                   | d1 = a touch list entry: Z set = its thing within PUSH_NEAR_PX of
    movem.l %d0-%d7/%a0-%a1/%a4,-(%sp)  | where the rod was (d6, d7), both ways - or, farther, a box thing whose
    movea.l %d1,%a0                     | boxes' outline is within NEAR_PAD (expert's piston and swinging arm
    move.w (%a0),%d0                    | reach 350-430 px from their place, the user 2026-12-13; the outline only
    lsl.w #7,%d0                        | for those: the crusher room's push ran over the frame with it for all)
    lea 0x100000,%a4
    adda.w %d0,%a4
    move.w 12(%a4),%d0
    sub.w %d6,%d0
    bpl.s 1f
    neg.w %d0
1:  cmpi.w #{PUSH_NEAR_PX},%d0
    bcc.s 5f
    move.w 14(%a4),%d0
    sub.w %d7,%d0
    bpl.s 2f
    neg.w %d0
2:  cmpi.w #{PUSH_NEAR_PX},%d0
    bcc.s 5f
7:  cmp.w %d0,%d0
    bra.s 9f
5:  move.w %d2,%d0                      | (farther: only a thing in place since last frame - the piston and the
    lsl.w #3,%d0                        | arm change shape, the crushers move; d2 its place in the list, TRACK_OLD's
    lea 0x{TRACK_OLD:X},%a1             | entry the same)
    adda.w %d0,%a1
    move.w (%a1)+,%d0
    cmp.w (%a0),%d0
    bne.s 8f
    move.l (%a1),%d0
    cmp.l 12(%a4),%d0
    bne.s 8f
    move.w 2(%a0),%d0
    cmpi.w #31,%d0
    bhi.s 8f
    move.l #0x{GENERIC:X},%d2
    btst %d0,%d2
    beq.s 8f
    add.w %d0,%d0
    lea 0x17704,%a0
    move.w 0(%a0,%d0.w),%d3
    bmi.s 8f
    movea.l %a4,%a0
    move.w %d6,%d0
    move.w %d7,%d2
    bsr.w bbox
    move.w %d4,%d3
    subi.w #{NEAR_PAD},%d3
    cmp.w %d0,%d3
    bgt.s 8f
    move.w %d5,%d3
    addi.w #{NEAR_PAD},%d3
    cmp.w %d0,%d3
    blt.s 8f
    move.w %d6,%d3
    subi.w #{NEAR_PAD},%d3
    cmp.w %d2,%d3
    bgt.s 8f
    move.w %d7,%d3
    addi.w #{NEAR_PAD},%d3
    cmp.w %d2,%d3
    bge.s 7b
8:  moveq #1,%d0
9:  movem.l (%sp)+,%d0-%d7/%a0-%a1/%a4
    rts
fastw:                                  | the maze's wall bits under the rod at 12 / 14 (a3) - the 3 words from x's
    movem.l %d1-%d7/%a0-%a2,-(%sp)      | (48 px), 24 rows from y, as 0x38480 reads them - ORed: d0 = 0 (Z set)
    moveq #0,%d0                        | no wall pixel there
    movea.l 0x108BBC,%a0                | (the map: a block number per 128 x 128 px)
    movea.l 0x108BAC,%a1                | (the blocks' bitmaps: 128 rows of 8 words)
    moveq #5,%d7                        | (32 blocks a map row; 64 when 0x108086 = 3, as 0x38480)
    cmpi.w #3,0x108086
    bne.s 1f
    moveq #6,%d7
1:  move.w 12(%a3),%d6
    lsr.w #4,%d6
    move.w %d6,%d1
    andi.w #7,%d1
    cmpi.w #5,%d1
    bhi.s fw_cols                       | (the 3 words in one block: a row at a time)
    move.w 14(%a3),%d4
    moveq #24,%d2
2:  bsr.s fw_ptr
    move.w %d4,%d1
    andi.w #127,%d1
    move.w #128,%d3                     | rows to the block's end
    sub.w %d1,%d3
    cmp.w %d2,%d3
    bls.s 3f
    move.w %d2,%d3
3:  sub.w %d3,%d2
    add.w %d3,%d4
    subq.w #1,%d3
4:  or.l (%a2),%d0
    or.w 4(%a2),%d0
    lea 16(%a2),%a2
    dbf %d3,4b
    tst.w %d2
    bne.s 2b
    bra.s fw_end
fw_cols:                                | (across two blocks: a word at a time)
    moveq #2,%d3
5:  move.w 14(%a3),%d4
    moveq #23,%d2
6:  bsr.s fw_ptr
7:  or.w (%a2),%d0
    lea 16(%a2),%a2
    addq.w #1,%d4
    subq.w #1,%d2
    bmi.s 8f
    move.w %d4,%d1
    andi.w #127,%d1
    bne.s 7b
    bra.s 6b
8:  addq.w #1,%d6
    dbf %d3,5b
fw_end:
    movem.l (%sp)+,%d1-%d7/%a0-%a2
    tst.l %d0
    rts
fw_ptr:                                 | a2 = the bitmap word at (column d6, row d4)
    move.w %d4,%d1
    lsr.w #7,%d1
    lsl.w %d7,%d1
    move.w %d6,%d5
    lsr.w #3,%d5
    add.w %d5,%d1
    add.w %d1,%d1
    move.w 0(%a0,%d1.w),%d1
    add.w %d1,%d1
    add.w %d1,%d1
    movea.l 0(%a1,%d1.w),%a2
    move.w %d4,%d1
    andi.w #127,%d1
    lsl.w #3,%d1
    move.w %d6,%d5
    andi.w #7,%d5
    add.w %d5,%d1
    add.w %d1,%d1
    adda.w %d1,%a2
    rts
setlist:                                | a0 = a list (to its end) -> the touch list
    lea 0x109804,%a1
1:  move.l (%a0)+,%d0
    move.l %d0,(%a1)+
    bpl.s 1b
    rts
testl:                                  | the rod against the touch list: Z clear = touching
    moveq #1,%d0
    subq.w #1,0x{BUDGET:X}              | (no tests left: as if touching)
    bmi.w 9f
    movem.l %d1-%d7/%a0-%a4/%a6,-(%sp)
    lea 0x108000,%a5
    movea.l %a3,%a0                     | tested: only the things whose boxes' outline meets the rod's (PUSH_SAVE;
    moveq #7,%d3                        | (the rod's boxes: 0x1769A's)
    bsr.w bbox                          | a box thing's test, 0x173C4, is up to 5 x 5 box pairs - pushes in
    movem.w %d4-%d7,0x{RODBOX:X}        | expert's crusher room ran over the frame)
    lea 0x109804,%a2
    lea 0x{PUSH_SAVE:X},%a1
2:  move.l (%a2)+,%d1
    bmi.s 5f
    movea.l %d1,%a0
    move.w 2(%a0),%d0                   | (a box thing: its type's test is 0x1769A; others - the windmills - kept)
    cmpi.w #31,%d0
    bhi.s 4f
    move.l #0x{GENERIC:X},%d2
    btst %d0,%d2
    beq.s 4f
    move.w 2(%a0),%d0                   | (its boxes: as 0x1769A, its type's mask from 0x17704; -1 none)
    add.w %d0,%d0
    lea 0x17704,%a4
    move.w 0(%a4,%d0.w),%d3
    bmi.s 2b
    move.w (%a0),%d0
    lsl.w #7,%d0
    lea 0x100000,%a0
    adda.w %d0,%a0
    bsr.w bbox
    cmp.w 0x{RODBOX + 2:X},%d4          | the outlines apart: not tested
    bgt.s 2b
    cmp.w 0x{RODBOX:X},%d5
    blt.s 2b
    cmp.w 0x{RODBOX + 6:X},%d6
    bgt.s 2b
    cmp.w 0x{RODBOX + 4:X},%d7
    blt.s 2b
4:  move.l %d1,(%a1)+
    bra.s 2b
5:  move.l #-1,(%a1)
    moveq #0,%d0
    cmpa.l #0x{PUSH_SAVE:X},%a1
    beq.s 6f
    movea.l %a3,%a0                     | (0x17590 past its list: a0 the rod, a1 the list)
    lea 0x{PUSH_SAVE:X},%a1
    jsr 0x175A0
6:  movem.l (%sp)+,%d1-%d7/%a0-%a4/%a6
9:  tst.w %d0
    rts
bbox:                                   | a0 = a thing, d3 = its boxes' mask (bit n: the box at +24 + 2n - only
    movem.l %d0-%d3/%a1-%a2,-(%sp)      | those: as 0x173C4; the others may hold anything, odd = an address
    movea.l 0x48008,%a2                 | error, the reset seen on professional): their outline (as 0x17494
    lea 24(%a0),%a1                     | places a box: x + the box's x .. + its width; y the same) -> d4 / d5 x
    move.w #0x7FFF,%d4                  | from / to, d6 / d7 y
    move.w #-0x8000,%d5
    move.w %d4,%d6
    move.w %d5,%d7
    move.w %d3,-(%sp)
    moveq #4,%d3
1:  tst.w (%sp)                         | (no more boxes: done - the crushers have 1)
    beq.s 6f
    move.w (%a1)+,%d0
    lsr.w (%sp)                         | (this box used?)
    bcc.s 2f
    tst.w %d0
    bmi.s 2f
    move.w 12(%a0),%d1
    add.w 0(%a2,%d0.w),%d1
    cmp.w %d4,%d1
    bge.s 3f
    move.w %d1,%d4
3:  moveq #0,%d2
    move.b 4(%a2,%d0.w),%d2
    add.w %d1,%d2
    cmp.w %d5,%d2
    ble.s 4f
    move.w %d2,%d5
4:  move.w 14(%a0),%d1
    add.w 2(%a2,%d0.w),%d1
    cmp.w %d6,%d1
    bge.s 5f
    move.w %d1,%d6
5:  moveq #0,%d2
    move.b 5(%a2,%d0.w),%d2
    add.w %d1,%d2
    cmp.w %d7,%d2
    ble.s 2f
    move.w %d2,%d7
2:  dbf %d3,1b
6:  addq.l #2,%sp
    movem.l (%sp)+,%d0-%d3/%a1-%a2
    rts
test:                                   | the touch list, then the walls
    bsr.w testl
    bne.w 9b
testw:                                  | the rod against the walls: Z clear = touching
    moveq #1,%d0
    subq.w #1,0x{BUDGET:X}
    bmi.w 9f
    movem.l %d1-%d7/%a0-%a4/%a6,-(%sp)
    lea 0x108000,%a5
    move.w 0x108EA6,-(%sp)              | the walls' pixels (the other sites' test: 0x383FA makes the rod's mask
    move.w 0x108EAA,-(%sp)              | at 0x108EA6 / AA, 0x38480 lays it on the maze's)
    move.w 12(%a3),0x108EA6
    move.w 14(%a3),0x108EAA
    bsr.w fastw                         | (no wall pixel at all under it: clear without the exact test - ~2500
    beq.s tw_skip                       | instructions when clear; a push frame ran over in the crusher room)
    jsr 0x383FA
    jsr 0x38480
tw_skip:
    move.w (%sp)+,0x108EAA
    move.w (%sp)+,0x108EA6
    tst.w %d0
    bne.w 8f
    move.w 12(%a3),%d1                  | the invisible walls: the area list (0x10A364, 16 bytes each, to a
    addi.w #22,%d1                      | negative word), its "push back" areas (action 9: 0x1FF10 runs 0x20DC0)
    move.w 14(%a3),%d2                  | around the rod's middle (+22, +22)
    addi.w #22,%d2
    lea 0x{AREA9:X},%a1                 | (the push's own list of them: AREA9; 1 = too many, the whole list)
    cmpi.l #1,(%a1)
    beq.s a9_all
a9_n:
    move.l (%a1)+,%d3
    beq.w 8f
    movea.l %d3,%a0
    move.w %d1,%d3
    sub.w 2(%a0),%d3
    move.w 6(%a0),%d4
    addi.w #22,%d4
    cmp.w %d4,%d3
    bhi.s a9_n
    move.w %d2,%d3
    sub.w 4(%a0),%d3
    move.w 8(%a0),%d4
    addi.w #22,%d4
    cmp.w %d4,%d3
    bhi.s a9_n
    moveq #1,%d0
    bra.w 8f
a9_all:
    lea 0x10A364,%a0
1:  tst.w (%a0)
    bmi.w 8f
    move.w 14(%a0),%d3
    bmi.s 2f
    andi.w #0x7FFC,%d3
    cmpi.w #36,%d3
    bne.s 2f
    move.w %d1,%d3
    sub.w 2(%a0),%d3
    move.w 6(%a0),%d4
    addi.w #22,%d4
    cmp.w %d4,%d3
    bhi.s 2f
    move.w %d2,%d3
    sub.w 4(%a0),%d3
    move.w 8(%a0),%d4
    addi.w #22,%d4
    cmp.w %d4,%d3
    bhi.s 2f
    moveq #1,%d0                        | in a wall
    bra.w 8f
2:  lea 16(%a0),%a0
    bra.s 1b
8:  movem.l (%sp)+,%d1-%d7/%a0-%a4/%a6
9:  tst.w %d0
    rts
tab: .word {push_tab}
""", why="TIME TRIAL: moving obstacles push the rod (no clipping)")
    # The 0x0E9420 run is full (2026-12-14): on in the 0x0242E4 run (15 KB; a read census of the attract and every
    # save found only the CPU's prefetch past the rts before it, at 0x0242E4 - so from 0x024300).
    assert all(b == 0xFF for b in rom.orig[0x024300:0x028000])
    rom.next_free = 0x024300
    shape = rom.place_code(f"""
    movem.l %d0-%d7/%a0-%a4/%a6,-(%sp)  | each listed thing in place since last frame (TRACK, TRACK_OLD) with plain
    lea 0x109804,%a2                    | boxes: its boxes' outline (OUTL), and how it moved (SHMOV: of each edge
    lea 0x{TRACK:X},%a1                 | pair, the one that moved more - a piston's tip; kept while still: the
    lea 0x{TRACK_OLD:X},%a4             | boxes jump every few frames and the touch test is a frame late)
    lea 0x{OUTL:X},%a3
    lea 0x{SHMOV:X},%a6
    moveq #11,%d1
1:  move.l (%a2)+,%d0
    bmi.w 9f
    movea.l %d0,%a0
    move.w (%a1),%d0
    cmp.w (%a4),%d0
    bne.w 7f
    move.l 2(%a1),%d0
    cmp.l 2(%a4),%d0
    bne.w 7f
    move.w 6(%a1),%d0                   | (its frame as last frame's: its boxes too - kept, at no cost; the
    cmp.w 6(%a4),%d0                    | crusher room ran 3 frames a second slower without this)
    beq.w 8f
    move.w (%a0),%d7
    move.w 2(%a0),%d0
    cmpi.w #31,%d0
    bhi.w 7f
    move.l #0x{GENERIC:X},%d2
    btst %d0,%d2
    beq.w 7f
    add.w %d0,%d0
    lea 0x17704,%a0
    move.w 0(%a0,%d0.w),%d3
    bmi.w 7f
    lsl.w #7,%d7
    lea 0x100000,%a0
    adda.w %d7,%a0
    bsr.w outl
    cmpi.w #-0x8000,(%a3)
    beq.s 6f
    move.w %d4,%d0
    sub.w (%a3),%d0
    move.w %d5,%d2
    sub.w 2(%a3),%d2
    bsr.w bigger
    move.w %d0,%d3
    move.w %d6,%d0
    sub.w 4(%a3),%d0
    move.w %d7,%d2
    sub.w 6(%a3),%d2
    bsr.w bigger
    exg %d0,%d3
    bsr.w swrap
    exg %d0,%d3
    bsr.w swrap
    bsr.w minor                         | (a piston's 1-2 px side wobble: none - its side way out went diagonal,
    move.w %d3,%d2                      | over its head)
    or.w %d0,%d2
    beq.s 6f
    move.w %d3,(%a6)
    move.w %d0,2(%a6)
6:  movem.w %d4-%d7,(%a3)
    bra.s 8f
7:  move.w #-0x8000,(%a3)
    clr.l (%a6)
8:  addq.l #8,%a1
    addq.l #8,%a4
    addq.l #8,%a3
    addq.l #4,%a6
    dbf %d1,1b
9:  movem.l (%sp)+,%d0-%d7/%a0-%a4/%a6
    rts
minor:                                  | (d3, d0) = (x, y): the smaller side under 1/4 of the other -> 0
    movem.l %d4-%d5,-(%sp)
    move.w %d3,%d4
    bpl.s 1f
    neg.w %d4
1:  move.w %d0,%d5
    bpl.s 2f
    neg.w %d5
2:  lsl.w #2,%d4
    cmp.w %d5,%d4
    bge.s 3f
    moveq #0,%d3
    bra.s 4f
3:  lsr.w #2,%d4
    lsl.w #2,%d5
    cmp.w %d4,%d5
    bge.s 4f
    moveq #0,%d0
4:  movem.l (%sp)+,%d4-%d5
    rts
swrap:                                  | d0: a jump of SHAPE_WRAP or more -> 0
    cmpi.w #{SHAPE_WRAP},%d0
    bge.s 1f
    cmpi.w #-{SHAPE_WRAP},%d0
    bgt.s 2f
1:  moveq #0,%d0
2:  rts
bigger:                                 | d0, d2 -> d0: the one farther from 0
    movem.l %d4-%d5,-(%sp)
    move.w %d0,%d4
    bpl.s 1f
    neg.w %d4
1:  move.w %d2,%d5
    bpl.s 2f
    neg.w %d5
2:  cmp.w %d4,%d5
    ble.s 3f
    move.w %d2,%d0
3:  movem.l (%sp)+,%d4-%d5
    rts
outl:                                   | a0 = a thing, d3 = its boxes' mask -> d4 / d5 x from / to, d6 / d7 y (as
    movem.l %d0-%d3/%a1-%a2,-(%sp)      | the push's bbox)
    movea.l 0x48008,%a2
    lea 24(%a0),%a1
    move.w #0x7FFF,%d4
    move.w #-0x8000,%d5
    move.w %d4,%d6
    move.w %d5,%d7
    move.w %d3,-(%sp)
    moveq #4,%d3
1:  tst.w (%sp)
    beq.s 6f
    move.w (%a1)+,%d0
    lsr.w (%sp)
    bcc.s 2f
    tst.w %d0
    bmi.s 2f
    move.w 12(%a0),%d1
    add.w 0(%a2,%d0.w),%d1
    cmp.w %d4,%d1
    bge.s 3f
    move.w %d1,%d4
3:  moveq #0,%d2
    move.b 4(%a2,%d0.w),%d2
    add.w %d1,%d2
    cmp.w %d5,%d2
    ble.s 4f
    move.w %d2,%d5
4:  move.w 14(%a0),%d1
    add.w 2(%a2,%d0.w),%d1
    cmp.w %d6,%d1
    bge.s 5f
    move.w %d1,%d6
5:  moveq #0,%d2
    move.b 5(%a2,%d0.w),%d2
    add.w %d1,%d2
    cmp.w %d7,%d2
    ble.s 2f
    move.w %d2,%d7
2:  dbf %d3,1b
6:  addq.l #2,%sp
    movem.l (%sp)+,%d0-%d3/%a1-%a2
    rts
""", why="TIME TRIAL: the shape tracker (things that push by changing shape in place)")
    ph = bytes.fromhex("4EB900FEDCBA")
    at = rom.data.find(ph)
    assert at > 0 and rom.data.find(ph, at + 1) < 0, "shape jsr?"
    rom.data[at + 2:at + 6] = shape.to_bytes(4, "big")
    zap_sites = ""
    LAMPS = [0x49C8, 0x4C94, 0x4E50, 0x5044]    # the sites' practice push back: first a fix script (0x2D708's 47th: the
    for t in LAMPS:                             # touch lamps - in a time trial they'd stay under the clock), skipped
        assert rom.data[t:t + 4] == bytes.fromhex("48E78002") and rom.data[t + 0x0E:t + 0x18] == bytes.fromhex("4EB900001F144CDF4001"), "lamps?"
    for i, (prev, nothing, site, lamp) in enumerate(zip(wall_prev, (0x4982, 0x4C4E, 0x4ED8, 0x4FE0), WALL_SITES, LAMPS)):   # (the sites' "nothing touched")
        zap_sites += f"""zap_{i}:
    tst.b 0x{0x10FD82:X}
    bne.s 1f
    cmpi.b #1,0x{TT_RAM:X}
    bne.s 1f
    jsr 0x{push:X}                      | out of whatever it touches, to the nearest free spot (or, squeezed,
    tst.w 0x{COOL:X}                    | as it was)
    bne.s 2f
    bsr.w zap_touch
    move.l #0x{lamp + 0x18:X},(%sp)     | (on past the practice's touch lamps)
    rts
2:
    move.w 0x108EAE,0x108EA6            | soon after a zap: pushed back, quietly, at no cost
    move.w 0x108EB0,0x108EAA
    move.l #0x{nothing:X},(%sp)         | (on as "nothing touched")
    rts
1:  jmp 0x{prev:X}
"""
    zap = rom.place_code(f"""
    bra.w zap_vbl                       | +0 the vblank's start: palette 10 yellow while a time trial plays
{"".join(f"    bra.w zap_{i}                    | +{4 + 4 * i} a wall touched (0x{site:X})" + chr(10) for i, site in enumerate(WALL_SITES))}
zap_vbl:
    tst.b 0x{0x10FD82:X}
    bne.s 9f
    movem.l %d0/%a0-%a1,-(%sp)
    cmpi.b #1,0x{TT_RAM:X}
    bne.s 5f
    cmpi.w #8,0x102960
    bne.s 5f
    cmpi.w #36,0x10806C
    bne.s 5f
    tst.b 0x{PAL_SAVED:X}
    bne.s 1f
    st 0x{PAL_SAVED:X}
    lea 0x{0x400000 + FLASH_PAL * 32:X},%a0
    lea 0x{PAL_SAVE:X},%a1
    moveq #7,%d0
2:  move.l (%a0)+,(%a1)+
    dbf %d0,2b
1:  lea yellow(%pc),%a0
    lea 0x{0x400000 + FLASH_PAL * 32:X},%a1
    moveq #7,%d0
3:  move.l (%a0)+,(%a1)+
    dbf %d0,3b
    bra.s 8f
5:  tst.b 0x{PAL_SAVED:X}               | not playing: the game's own colours back
    beq.s 8f
    clr.b 0x{PAL_SAVED:X}
    lea 0x{PAL_SAVE:X},%a0
    lea 0x{0x400000 + FLASH_PAL * 32:X},%a1
    moveq #7,%d0
4:  move.l (%a0)+,(%a1)+
    dbf %d0,4b
8:  movem.l (%sp)+,%d0/%a0-%a1
9:  jmp 0x{prev_vs:X}

zap_touch:                              | a time trial's touch: 5 s on, the flash, practice's push back (Z set)
    move.w #{COOL_LEN},0x{COOL:X}
    addi.w #{PENALTY},0x{TT_T:X}
    cmpi.w #{LIMIT},0x{TT_T:X}
    bls.s 2f
    move.w #{LIMIT},0x{TT_T:X}
2:  move.w #{FLASH_LEN},0x{FLASH:X}
    addq.w #1,0x{CUR_ZAPS:X}
    move.w #3,0x{TOUCHES:X}
    ori.b #4,%ccr
    rts
{zap_sites}
yellow: .word {w(yellow)}
""", why="TIME TRIAL: a zap = 5 s, the rod pushed back, the clock flashes yellow")
    for i, site in enumerate(WALL_SITES):
        rom.write(site + 2, (zap + 4 + 4 * i).to_bytes(4, "big"), expect=wall_prev[i].to_bytes(4, "big"),
                  why="a wall touched: in a time trial, 5 s and the push back")
    rom.write(0x1294, zap.to_bytes(4, "big"), expect=prev_vs.to_bytes(4, "big"),
              why="the vblank's start: the zap flash's yellow")

    # --- TIME TRIAL: no checkpoint bonuses, no 1UP screen (the user, 2026-12-10: tries don't count in a time trial) --
    # A zone's end runs the course's event (0x12CFE: table 0x12D1E by course, then zone): the bonus ones (the slot
    # machine 0x12D58, 0x12DA0, 0x12DE8 - each a scene that pays a try) give way in a time trial to the plain one
    # (0x12D52). A course's end (0xAC26, patch 340's no_1up above): in a time trial, straight past the 1UP screen.
    no_bonus = rom.place_code(f"""
    tst.b 0x{0x10FD82:X}
    bne.s 1f
    cmpi.b #1,0x{TT_RAM:X}
    bne.s 1f
    jmp 0x12D52                         | a time trial: no bonus scene
1:  lea 0x12D1E,%a0                     | (the instructions replaced)
    move.w 0x86(%a5),%d0
    jmp 0x12D06
""", why="TIME TRIAL: no checkpoint bonus")
    rom.write(0x12CFE, bytes.fromhex("4EF9") + no_bonus.to_bytes(4, "big"), expect=bytes.fromhex("41FA001E302D"),
              why="a zone's end: no bonus scene in a time trial")
    prev_1up = rom.u32(0xAC28)
    tt_1up = rom.place_code(f"""
    tst.b 0x{0x10FD82:X}
    bne.s 1f
    tst.b 0x{TT_RAM:X}
    beq.s 1f
    jmp 0xAC70                          | a time trial: no 1UP screen
1:  jmp 0x{prev_1up:X}
""", why="TIME TRIAL: no 1UP screen")
    rom.write(0xAC28, tt_1up.to_bytes(4, "big"), expect=prev_1up.to_bytes(4, "big"),
              why="a course's end: no 1UP in a time trial")

    # --- TIME TRIAL: a checkpoint without its NEXT TIME / BONUS TIME count (the user, 2026-12-10) -----------------
    # A checkpoint's timer 0x10A852 runs 300 -> 181 with the bonus count (scripts and digits), then the traffic light
    # (181 -> 0) and the go (-60 -> 0). In a time trial it starts at the light: above 181, it's set to 181 (the
    # bonus count's points 0x10A854 cleared) as 0x13C62 reads it.
    cp_skip = rom.place_code(f"""
    tst.b 0x{0x10FD82:X}
    bne.s 1f
    cmpi.b #1,0x{TT_RAM:X}
    bne.s 1f
    cmpi.w #181,0x10A852
    ble.s 1f
    clr.w 0x10A854                      | (no bonus points)
    cmpi.w #3,0x108086                  | (professional's odd checkpoints: above 181 the game goes on to step 76,
    bne.s 2f                            | the next part's load and its count of the points, 0x13EA6 / 0x60B2;
    btst #0,0x108089                    | left so - set to 181 the course stopped there, the user 2026-12-13)
    bne.s 1f
2:  move.w #181,0x10A852
1:  moveq #0,%d0                        | (the instructions replaced: their flags too)
    move.w 0x10A852,%d0
    rts
""", why="TIME TRIAL: a checkpoint without its bonus count")
    rom.write(0x13C62, jsr(cp_skip), expect=bytes.fromhex("7000302D2852"),
              why="a checkpoint: no bonus count in a time trial")

    # --- TIME TRIAL: its own best times (the user, 2026-12-10: a different way of timing) -----------------------
    # Each course's finish compares its time (d0 = 0x10A812, the clock's in a time trial) with the course's record
    # (0x2010E / 202F0 / 207CA / 20C86: tst.w <record>, patch 340's BABY hook). In a time trial that's done against
    # TTB (16 bytes a course: the time, 0 = none, the checkpoints, the zaps, the initials) instead - the regular records, COURSE RECORD and the initials left alone.
    # TT_NEW = 1 + course when the run set a time trial record (for the results screen). TT_MAGIC marks the table
    # as set up (cleared at the first time trial: RAM can hold anything at power-on).
    TT_NEW = 0x10ED54                   # (spare RAM) byte
    TT_MAGIC = 0x10ED56                 # (spare RAM) word: 0x5454 = TTB set up
    for course, (site, after) in enumerate(((0x2010E, 0x2013A), (0x202F0, 0x20318), (0x207CA, 0x207F2),
                                            (0x20C86, 0x20CAE))):
        prev_rec = rom.u32(site + 2)
        e = TTB + 16 * course
        tt_rec = rom.place_code(f"""
    tst.b 0x{0x10FD82:X}
    bne.w 1f
    cmpi.b #1,0x{TT_RAM:X}
    bne.w 1f
    movem.l %d1/%a0-%a1,-(%sp)
    cmpi.w #0x5454,0x{TT_MAGIC:X}       | (first time: the table empty)
    beq.s 2f
    lea 0x{TTB:X},%a0
    moveq #15,%d1
0:  clr.l (%a0)+
    dbf %d1,0b
    move.w #0x5454,0x{TT_MAGIC:X}
2:  lea 0x{e:X},%a0                     | the record as it was (the results' BEST)
    lea 0x{OLD:X},%a1
    moveq #3,%d1
0:  move.l (%a0)+,(%a1)+
    dbf %d1,0b
    clr.b 0x{TT_NEW:X}
    subq.w #6,%d0                       | (the clock's own time: see clk_main)
    tst.w 0x{e:X}
    beq.s 3f
    cmp.w 0x{e:X},%d0
    bcc.s 4f
3:  move.w %d0,0x{e:X}                  | a time trial record: the time, checkpoints, zaps
    move.l 0x{CUR_SPL:X},0x{e + 2:X}
    move.l 0x{CUR_SPL + 4:X},0x{e + 6:X}
    move.w 0x{CUR_ZAPS:X},0x{e + 8:X}
    move.b #{1 + course},0x{TT_NEW:X}
4:  movem.l (%sp)+,%d1/%a0-%a1
    addi.l #{after - site - 6},(%sp)    | past the regular record
    rts
1:  jmp 0x{prev_rec:X}
""", why="TIME TRIAL: its own records")
        rom.write(site + 2, tt_rec.to_bytes(4, "big"), expect=prev_rec.to_bytes(4, "big"),
                  why="a course's finish: a time trial's record kept apart")

    # --- TIME TRIAL: the results screen (the user's pick of the mock-ups, 2026-12-11: "C", with initials) ---------
    # After the goal (when the game's own results table ends, 0x9CD4) and after a time over (the miss's "a try
    # taken", 0x99AE): RESULTS in the heading font over the time trial's wallpaper; a box with the course, a row a
    # checkpoint, the goal and the zaps - this run's TIME and the course's BEST (the record before this run, with its
    # initials); NEW RECORD (then the initials, entered here) or OUT OF TIME; then TRY AGAIN (the course again, from
    # its start: the game's restart after a miss, 0x9A50) or EXIT (to the title, as B does). The small font's gaps
    # are backed by black sprites (190-206, palette 16's colour 1 - as the options' box).
    # The records (TTB, a course 16 bytes): +0 the goal's time (0 = none), +2 the checkpoints' times (3 words), +8 the
    # zaps, +10 the initials (3 bytes). A run's own: CUR_SPL (the checkpoints, kept as the zone 0x108088 goes up),
    # CUR_ZAPS. OLD = the course's record as it was before the run (what BEST shows).
    LAST_INI = 0x10EDBA                 # (spare RAM) 3 bytes: the initials last entered (the next entry starts there)
    RES_OUT = 0x10EDBE                  # (spare RAM) byte: 1 = out of time
    NCP = [0, 2, 2, 3]                  # checkpoints a course (practice none)
    NAMES = ["PRACTICE COURSE", "NOVICE COURSE", "EXPERT COURSE", "PROFESSIONAL COURSE"]
    SPR_B, SPR_BN = 190, 17             # the backing: 17 sprites x 16 px from column 3, rows 8-19
    HEAD_R, BOX_R0, BOX_R1, NAME_R, COLS_R, ITEM_R, STAT_R = 3, 5, 22, 6, 9, 10, 20
    MENU_R0, MENU_C0, MENU_C1 = 23, 11, 28
    LABEL_C, TIME_C, BEST_C, INI_C = 5, 21, 29, 25
    vr = lambda c, r: 0x7000 + 32 * c + r

    def tall_cells(cells, col, row, text):
        for i, ch in enumerate(text):
            o = ord(ch)
            if ch == ' ':
                top = bot = 0xEC0
            else:
                top = 0xEC0 + (o & 15) + ((o >> 4) & 1) * 0x20
                bot = top + 0x10
            cells[(col + i, row)] = 0x6000 | top
            cells[(col + i, row + 1)] = 0x6000 | bot

    def small_cells(cells, col, row, text):
        for i, ch in enumerate(text):
            cells[(col + i, row)] = 0x6EC0 if ch == ' ' else 0x6000 | (0xF00 + ord(ch) - 0x30)

    def head_cells(cells, col, row, text):
        for i, ch in enumerate(text):
            n = ord(ch) - 65
            top = 0x440 + (n // 8) * 0x20 + (n % 8) * 2
            for k in range(2):
                cells[(col + 2 * i + k, row)] = 0x9000 | (top + k)
                cells[(col + 2 * i + k, row + 1)] = 0x9000 | (top + 0x10 + k)

    def box_cells(cells, c0, r0, c1, r1):
        for c in range(c0, c1 + 1):
            for r in range(r0, r1 + 1):
                if r == r0:
                    w = 0x65EE if c == c0 else 0x6600 if c == c1 else 0x65EF
                elif r == r1:
                    w = 0x65FE if c == c0 else 0x6610 if c == c1 else 0x65FF
                else:
                    odd = (r - r0) % 2
                    w = (0x6601 if odd else 0x6611) if c == c0 else (0x6602 if odd else 0x6612) if c == c1 else 0x6EC0
                cells[(c, r)] = w

    def fix_runs(cells):                    # [VRAM, count - 1, words...] along each row, 0 at the end
        out = []
        for r in sorted({r for c, r in cells}):
            cs = sorted(c for c, rr in cells if rr == r)
            while cs:
                n = 1
                while n < len(cs) and cs[n] == cs[0] + n:
                    n += 1
                out += [vr(cs[0], r), n - 1] + [cells[(c, r)] for c in cs[:n]]
                cs = cs[n:]
        return out + [0]

    cells = {}                          # the same on every course's screen
    head_cells(cells, 13, HEAD_R, "RESULTS")
    box_cells(cells, 2, BOX_R0, 37, BOX_R1)
    small_cells(cells, TIME_C, COLS_R, "TIME")
    small_cells(cells, BEST_C, COLS_R, "BEST")
    box_cells(cells, MENU_C0, MENU_R0, MENU_C1, MENU_R0 + 5)
    tall_cells(cells, MENU_C0 + 3, MENU_R0 + 1, "TRY AGAIN")
    tall_cells(cells, MENU_C0 + 3, MENU_R0 + 3, "EXIT")
    common = fix_runs(cells)
    screens = []
    for course in range(4):
        cells = {}
        tall_cells(cells, 20 - len(NAMES[course]) // 2, NAME_R, NAMES[course])
        labels = ["CHECKPOINT %d" % (i + 1) for i in range(NCP[course])] + ["GOAL", "ZAPS"]
        for i, l in enumerate(labels):
            small_cells(cells, LABEL_C, ITEM_R + 2 * i, l)
        screens.append(fix_runs(cells))
    stat = {}
    for name, text in (("new", "NEW RECORD"), ("out", "OUT OF TIME")):
        cells = {}
        tall_cells(cells, 12 if name == "new" else 20 - len(text) // 2, STAT_R, text)
        stat[name] = fix_runs(cells)
    solid = rom.add_sprite_tile([[1] * 16 for _ in range(16)], why="time trial results: the black backing", share=True)
    b_tile, b_attr = solid & 0xFFFF, (16 << 8) | ((solid >> 16) << 4)
    b_y = 8 * (COLS_R - 2)
    b_scb3 = (((496 - b_y) & 0x1FF) << 7) | 6
    to_title = None
    for h in find_all(rom, bytes.fromhex("42790010A87E"), 0x0E0000):
        if rom.u16(h - 30) == 0x13FC and rom.u32(h - 20) == 0xC004C2:
            to_title = h - 30
    assert to_title, "time trial: to_title"
    prev_miss = rom.u32(0x99AE + 2)
    W = lambda v: ", ".join("0x%04X" % (x & 0xFFFF) for x in v)
    res = rom.place_code(f"""
    bra.w res_goal                      | +0 the goal's results table over (in place of move.w #-1,0x7E(a5))
    bra.w res_miss                      | +4 a miss's "a try taken" (0x99AE)
res_goal:
    tst.b 0x{0x10FD82:X}
    bne.w 9f
    cmpi.b #1,0x{TT_RAM:X}
    bne.w 9f
    clr.b 0x{RES_OUT:X}
    bsr.w results
    tst.w %d4
    bne.w 8f
    move.l #0x9E64,(%sp)                | TRY AGAIN: the game's restart, then out of the goal's step
    clr.w 0x108088
    clr.w 0x10808A
    jmp 0x9A50
8:  jmp 0x{to_title:X}                  | EXIT
9:  move.w #-1,0x10807E                 | (the instruction replaced)
    rts

res_miss:
    tst.b 0x{0x10FD82:X}
    bne.w 9f
    cmpi.b #1,0x{TT_RAM:X}
    bne.w 9f
    cmpi.w #{LIMIT},0x{TT_T:X}
    bcs.w 7f
    clr.b 0x{PUSH_KEEP:X}
    move.b #1,0x{RES_OUT:X}             | a time over: OUT OF TIME, the record (BEST) as it is
    move.w 0x108086,%d0
    lsl.w #4,%d0
    lea 0x{TTB:X},%a0
    lea 0x{OLD:X},%a1
    move.l (%a0,%d0.w),(%a1)+
    move.l 4(%a0,%d0.w),(%a1)+
    move.l 8(%a0,%d0.w),(%a1)+
    move.l 12(%a0,%d0.w),(%a1)+
    clr.b 0x{TT_NEW:X}
    bsr.w results
    tst.w %d4
    bne.w 8f
    clr.w 0x108088                      | TRY AGAIN: from the course's start
    clr.w 0x10808A
    move.l #0x9A50,(%sp)
    rts
8:  jmp 0x{to_title:X}
7:  tst.b 0x{PUSH_KEEP:X}               | a squeeze: the try given back
    beq.w 9f
    addq.w #1,0x10808E
9:  jmp 0x{prev_miss:X}

results:                                | d4 = 0 TRY AGAIN, 1 EXIT
    movem.l %d0-%d3/%d5-%d7/%a0-%a6,-(%sp)
    move.b #1,0x{OWN20:X}
    lea 0x108000,%a5
    jsr 0xC004C2
    bsr.w r_hide
    move.w #1,0x{BG_REQ:X}
    move.w -21782(%a5),-(%sp)
    jsr 0x1B372                         | the wallpaper (its colours: the time trial's, patch 340's hook)
    move.w (%sp)+,-21782(%a5)
    lea 0x108000,%a5
    jsr 0x{wall:X}
    bsr.w r_vwait
    lea r_pal(%pc),%a0                  | the wallpaper's colours, at the vblank's start
    lea 0x400200,%a1
    moveq #7,%d0
1:  move.l (%a0)+,(%a1)+
    dbf %d0,1b
    lea r_common(%pc),%a2               | the screen: the same on all, then the course's
    bsr.w r_runs
    move.w 0x108086,%d0
    add.w %d0,%d0
    add.w %d0,%d0
    lea r_screens(%pc),%a2
    move.l (%a2,%d0.w),%a2
    bsr.w r_runs
    lea r_new(%pc),%a2
    tst.b 0x{RES_OUT:X}
    beq.w 2f
    lea r_out(%pc),%a2
    bsr.w r_runs
    bra.w 3f
2:  tst.b 0x{TT_NEW:X}
    beq.w 3f
    bsr.w r_runs
3:  bsr.w r_numbers
    bsr.w r_backing
    tst.b 0x{TT_NEW:X}
    beq.w 4f
    bsr.w r_initials
4:  bsr.w r_choice
    jsr 0xC004C2                        | the way out: text and backing off, our flags back
    lea 0x3C0000,%a0
    move.w #1,4(%a0)
    move.w #0x{0x8200 + SPR_B:X},(%a0)
    moveq #{SPR_BN - 1},%d0
5:  move.w #0,2(%a0)
    dbf %d0,5b
    clr.b 0x{RULES_UP:X}
    move.b #2,0x{BOX_REQ170:X}
    move.b #2,0x{PAL9_REQ:X}
    clr.b 0x{OWN20:X}
    bsr.w r_vwait
    movem.l (%sp)+,%d0-%d3/%d5-%d7/%a0-%a6
    rts

r_runs:                                 | a2 = [VRAM, count - 1, words...] ... 0
    lea 0x3C0000,%a0
    move.w #32,4(%a0)
1:  move.w (%a2)+,%d1
    beq.w 3f
    move.w %d1,(%a0)
    nop
    nop
    move.w (%a2)+,%d2
2:  move.w (%a2)+,2(%a0)
    dbf %d2,2b
    bra.w 1b
3:  rts

r_numbers:                              | the times and zaps: this run's (TIME), the record's (BEST)
    move.w 0x108086,%d6
    lea r_ncp(%pc),%a3
    moveq #0,%d5
    move.b (%a3,%d6.w),%d5              | d5 = checkpoints
    moveq #0,%d7                        | d7 = the row's index
1:  cmp.w %d5,%d7
    bcc.w 3f
    move.w %d7,%d0                      | a checkpoint: this run's, if reached
    add.w %d0,%d0
    lea 0x{CUR_SPL:X},%a0
    move.w (%a0,%d0.w),%d0
    cmp.w 0x{PREV_ZONE:X},%d7
    bcs.w 2f
    moveq #0,%d0
2:  moveq #{TIME_C},%d1
    bsr.w r_time
    move.w %d7,%d0
    add.w %d0,%d0
    lea 0x{OLD + 2:X},%a0
    move.w (%a0,%d0.w),%d0
    tst.w 0x{OLD:X}                     | (no record: none)
    bne.w 21f
    moveq #0,%d0
21: moveq #{BEST_C},%d1
    bsr.w r_time
    addq.w #1,%d7
    bra.w 1b
3:  moveq #0,%d0                        | the goal: this run's (none when out of time)
    tst.b 0x{RES_OUT:X}
    bne.w 4f
    move.w 0x{TT_T:X},%d0
4:  moveq #{TIME_C},%d1
    bsr.w r_time
    move.w 0x{OLD:X},%d0
    moveq #{BEST_C},%d1
    bsr.w r_time
    addq.w #1,%d7                       | the zaps
    move.w 0x{CUR_ZAPS:X},%d0
    moveq #{TIME_C},%d1
    bsr.w r_count
    tst.w 0x{OLD:X}
    beq.w 5f
    move.w 0x{OLD + 8:X},%d0
    moveq #{BEST_C},%d1
    bsr.w r_count
    lea 0x{OLD + 10:X},%a1              | the record's initials, after BEST
    move.w #0x{vr(BEST_C + 5, COLS_R):X},%d1
    bsr.w r_ini_small
5:  rts

r_vram:                                 | d1 = column, d7 = the row's index -> d1 = VRAM, a0 = the port, along a row
    lsl.w #5,%d1
    addi.w #0x{0x7000 + ITEM_R:X},%d1
    add.w %d7,%d1
    add.w %d7,%d1
    lea 0x3C0000,%a0
    move.w #32,4(%a0)
    move.w %d1,(%a0)
    rts

r_time:                                 | d0 = frames (0 = none), d1 = column: M:SS.T in the small font
    bsr.w r_vram
    tst.w %d0
    bne.w 1f
    moveq #5,%d2
0:  move.w #0x6EC0,2(%a0)
    dbf %d2,0b
    rts
1:  andi.l #0xFFFF,%d0
    divu #6,%d0                         | tenths
    andi.l #0xFFFF,%d0
    divu #600,%d0                       | minutes, tenths left
    move.w %d0,%d2
    addi.w #0x6F00,%d2
    move.w %d2,2(%a0)
    move.w #0x6F0A,2(%a0)               | :
    swap %d0
    andi.l #0xFFFF,%d0
    divu #100,%d0                       | the seconds' tens
    move.w %d0,%d2
    addi.w #0x6F00,%d2
    move.w %d2,2(%a0)
    swap %d0
    andi.l #0xFFFF,%d0
    divu #10,%d0
    move.w %d0,%d2
    addi.w #0x6F00,%d2
    move.w %d2,2(%a0)
    move.w #0x6EFD,2(%a0)               | .
    swap %d0
    addi.w #0x6F00,%d0
    move.w %d0,2(%a0)
    rts

r_count:                                | d0 = 0-99, d1 = column
    bsr.w r_vram
    andi.l #0xFFFF,%d0
    cmpi.w #99,%d0
    bls.w 1f
    moveq #99,%d0
1:  divu #10,%d0
    tst.w %d0
    beq.w 2f
    addi.w #0x6F00,%d0
    move.w %d0,2(%a0)
2:  swap %d0
    addi.w #0x6F00,%d0
    move.w %d0,2(%a0)
    rts

r_ini_small:                            | a1 = 3 initials, d1 = VRAM: in the small font
    lea 0x3C0000,%a0
    move.w #32,4(%a0)
    move.w %d1,(%a0)
    moveq #2,%d2
1:  moveq #0,%d0
    move.b (%a1)+,%d0
    addi.w #0x6F00 - 0x30,%d0
    move.w %d0,2(%a0)
    dbf %d2,1b
    rts

r_backing:                              | black sprites behind the small font's rows
    lea 0x3C0000,%a0
    move.w #1,4(%a0)
    move.w #{SPR_B * 64},%d0
    moveq #{SPR_BN - 1},%d3
1:  move.w %d0,(%a0)
    moveq #5,%d1
2:  move.w #0x{b_tile:04X},2(%a0)
    nop
    move.w #0x{b_attr:04X},2(%a0)
    dbf %d1,2b
    addi.w #64,%d0
    dbf %d3,1b
    move.w #0x{0x8000 + SPR_B:X},(%a0)
    moveq #{SPR_BN - 1},%d3
3:  move.w #0x0FFF,2(%a0)
    dbf %d3,3b
    move.w #0x{0x8200 + SPR_B:X},(%a0)
    move.w #0x{b_scb3:04X},2(%a0)
    moveq #{SPR_BN - 2},%d3
4:  move.w #0x40,2(%a0)
    dbf %d3,4b
    move.w #0x{0x8400 + SPR_B:X},(%a0)
    move.w #0x{16 << 7:X},2(%a0)
    rts

r_tall:                                 | d0 = a letter, d1 = VRAM of its top: the tall font
    lea 0x3C0000,%a0
    move.w #1,4(%a0)
    move.w %d1,(%a0)
    cmpi.b #0x20,%d0
    bne.w 1f
    move.w #0x6EC0,2(%a0)
    nop
    move.w #0x6EC0,2(%a0)
    rts
1:  move.w %d0,%d2
    andi.w #15,%d2
    btst #4,%d0
    beq.w 2f
    addi.w #0x20,%d2
2:  addi.w #0x6EC0,%d2
    move.w %d2,2(%a0)
    nop
    addi.w #0x10,%d2
    move.w %d2,2(%a0)
    rts

r_initials:                             | a new record: three letters (Up / Down, A next, B back)
    lea 0x{LAST_INI:X},%a1
    cmpi.b #0x41,(%a1)                  | (none yet: AAA)
    bcs.w 0f
    cmpi.b #0x5A,(%a1)
    bls.w 11f
0:  move.b #0x41,(%a1)
    move.b #0x41,1(%a1)
    move.b #0x41,2(%a1)
11: moveq #0,%d5                        | the letter being entered
    moveq #0,%d6                        | the frame count (the blink)
1:  bsr.w r_ini_draw
    bsr.w r_vwait
    addq.w #1,%d6
    move.b 0x10FD97,%d7
    or.b 0x10FD9D,%d7
    move.b 0x10FD98,%d2                 | (the BIOS's repeat: held Up / Down run on)
    or.b 0x10FD9E,%d2
    btst #0,%d2                         | Up: the next letter
    beq.w 4f
    addq.b #1,(%a1,%d5.w)
    cmpi.b #0x5A,(%a1,%d5.w)
    bls.w 4f
    move.b #0x41,(%a1,%d5.w)
4:  btst #1,%d2                         | Down: the one before
    beq.w 5f
    subq.b #1,(%a1,%d5.w)
    cmpi.b #0x41,(%a1,%d5.w)
    bcc.w 5f
    move.b #0x5A,(%a1,%d5.w)
5:  bsr.w r_start
    btst #4,%d7                         | A (or Start): on to the next
    bne.w 6f
    tst.b %d0
    beq.w 7f
6:  addq.w #1,%d5
    moveq #0,%d6
    cmpi.w #3,%d5
    bcs.w 1b
    move.w 0x108086,%d0                 | done: into the record, all three shown
    lsl.w #4,%d0
    lea 0x{TTB + 10:X},%a0
    move.b (%a1),(%a0,%d0.w)
    move.b 1(%a1),1(%a0,%d0.w)
    move.b 2(%a1),2(%a0,%d0.w)
    bra.w r_ini_draw
7:  btst #5,%d7                         | B: back one
    beq.w 1b
    tst.w %d5
    beq.w 1b
    subq.w #1,%d5
    bra.w 1b

r_ini_draw:                             | a1 = the letters, d5 = the one entered (it blinks), d6 = the frame
    moveq #2,%d3
2:  moveq #0,%d0
    move.b (%a1,%d3.w),%d0
    cmp.w %d5,%d3
    bne.w 3f
    btst #3,%d6
    beq.w 3f
    moveq #0x20,%d0
3:  move.w %d3,%d1
    lsl.w #5,%d1
    addi.w #0x{vr(INI_C, STAT_R):X},%d1
    bsr.w r_tall
    dbf %d3,2b
    rts

r_choice:                               | TRY AGAIN / EXIT: d4
    moveq #0,%d4
    bsr.w r_start
1:  moveq #1,%d3
2:  move.w %d3,%d1
    lsl.w #1,%d1
    addi.w #0x{vr(MENU_C0 + 1, MENU_R0 + 1):X},%d1
    moveq #0x20,%d0
    cmp.w %d3,%d4
    bne.w 3f
    move.w #0x5F,%d0                    | the tall font's arrow (0xEEF / 0xEFF)
3:  bsr.w r_tall
    dbf %d3,2b
    bsr.w r_vwait
    bsr.w r_start
    move.b %d0,%d6
    move.b 0x10FD97,%d7
    or.b 0x10FD9D,%d7
    move.b %d7,%d0
    andi.b #3,%d0                       | Up / Down: the other
    beq.w 4f
    eori.w #1,%d4
4:  btst #5,%d7                         | B: EXIT
    beq.w 5f
    moveq #1,%d4
    rts
5:  btst #4,%d7                         | A or Start: this one
    bne.w 6f
    tst.b %d6
    beq.w 1b
6:  rts

r_start:                                | d0 = Start newly pressed (as patch 020's read_start)
    move.b 0x380000,%d0
    not.b %d0
    andi.b #0x05,%d0
    move.b 0x{RAM20 + 3:X},%d1
    move.b %d0,0x{RAM20 + 3:X}
    not.b %d1
    and.b %d1,%d0
    rts
r_vwait:
    bset #7,0x104B6F
1:  tst.b 0x104B6F
    bmi.w 1b
    rts
r_hide:
    lea 0x3C0000,%a0
    move.w #1,4(%a0)
    move.w #0x8201,(%a0)
    nop
    nop
    move.w #380,%d0
1:  move.w #0,2(%a0)
    dbf %d0,1b
    rts

r_ncp: .byte {", ".join(str(n) for n in NCP)}
    .even
r_pal: .word {W(PINK_A)}
r_screens: .long {", ".join("s%d" % i for i in range(4))}
{"".join("s%d: .word %s" % (i, W(scr)) + chr(10) for i, scr in enumerate(screens))}
r_common: .word {W(common)}
r_new: .word {W(stat["new"])}
r_out: .word {W(stat["out"])}
""", why="TIME TRIAL: the results screen")
    rom.write(0x9CD4, jsr(res), expect=bytes.fromhex("3B7CFFFF007E"), why="the goal: a time trial's results")
    rom.write(0x99AE + 2, (res + 4).to_bytes(4, "big"), expect=prev_miss.to_bytes(4, "big"),
              why="a time over: a time trial's results")

    # --- TIME TRIAL: TRY AGAIN on the practice course keeps its colours (the user, 2026-12-13: the background black) -
    # A time trial's TRY AGAIN restarts the course in place; the countdown's fade-in (0x22FB2) always fades palette 64
    # on, but practice's colours sit at 80 (an original bug, as practice never restarted in place) - patch 250 points
    # it at 80 in 2P (its fade_pal, through 0x22FC4's jsr); here in a time trial too.
    prev_fade = rom.u32(0x22FC4 + 2)
    assert rom.u16(0x22FC4) == 0x4EB9
    tt_fade = rom.place_code(f"""
    tst.b 0x{0x10FD82:X}
    bne.s 1f
    cmpi.b #1,0x{TT_RAM:X}
    bne.s 1f
    tst.w 0x108086
    bne.s 1f
    move.w #0x0A00,%d0                  | a time trial on practice: its own palettes, 80 on
    jmp 0x22584
1:  jmp 0x{prev_fade:X}
""", why="TIME TRIAL: practice's TRY AGAIN fades in its own colours")
    rom.write(0x22FC4 + 2, tt_fade.to_bytes(4, "big"), expect=prev_fade.to_bytes(4, "big"),
              why="the countdown's fade-in: practice's colours in a time trial")

    # --- TIME TRIAL: no tries icon under the clock (the user, 2026-12-13: tries don't count in a time trial) ---------
    # 0x3D3E (each frame in play) draws the tries (0x10808C) under the clock box, fix columns 32-37, rows 8-10: up to 3
    # rods (2 columns each, from 36 leftwards), or a rod at 33, an x at 35 and the number at 36-37. In a time trial
    # those cells are blanked instead (as they are at 0 tries).
    tries = rom.place_code(f"""
    tst.b 0x{0x10FD82:X}
    bne.s 1f
    cmpi.b #1,0x{TT_RAM:X}
    bne.s 1f
    move.l %a0,-(%sp)                   | a time trial: the cells blank
    move.l %d0,-(%sp)
    lea 0x3C0002,%a0
    move.w #32,2(%a0)                   | (across a row)
    move.w #0x{0x7000 + 32 * 32 + 8:X},%d0
2:  move.w %d0,-2(%a0)
    move.w #0x00FF,(%a0)
    move.w #0x00FF,(%a0)
    move.w #0x00FF,(%a0)
    move.w #0x00FF,(%a0)
    move.w #0x00FF,(%a0)
    move.w #0x00FF,(%a0)
    addq.w #1,%d0
    cmpi.w #0x{0x7000 + 32 * 32 + 11:X},%d0
    bne.s 2b
    move.w #1,2(%a0)                    | (as the game leaves it)
    move.l (%sp)+,%d0
    movea.l (%sp)+,%a0
    addq.l #4,%sp                       | (0x3D3E's caller: nothing drawn)
    rts
1:  moveq #0,%d7                        | (the instructions replaced: Z = no tries)
    move.w 0x10808C,%d7
    rts
""", why="TIME TRIAL: no tries icon")
    rom.write(0x3D3E, jsr(tries), expect=bytes.fromhex("7E003E2D008C"), why="the tries under the clock: none in a time trial")

    # --- TIME TRIAL: practice's tour without the rules ticker (the user, 2026-12-13: not needed in a time trial) ------
    # Patch 250 gives 2P its own practice tour list (the others' blinking sign, no rules ticker - 0xC88A + 4 lines) and
    # lets it be skipped from the start (practice's can't before its 6th step - that counted the ticker's steps): a
    # time trial takes the same list and skip. 0xC4CC / 0xC4A0's jsrs go to 250's hooks (found by pattern).
    lst = rom.u32(0xC544)
    tour0 = [rom.u32(lst + 4 * i) for i in range(30)]
    tour0 = tour0[:tour0.index(0xFFFFFFFF) + 2]
    tour0 = tour0[:2] + [0xCA5C, 0] + tour0[12:]
    tour2p = rom.data.find(b"".join(v.to_bytes(4, "big") for v in tour0), 0x0F0000)
    assert tour2p > 0, "TT tour: patch 250's practice list?"
    prev_list, prev_skip = rom.u32(0xC4CC + 2), rom.u32(0xC4A0 + 2)
    assert rom.u16(0xC4CC) == 0x4EB9 and rom.u16(0xC4A0) == 0x4EB9
    tt_tour = rom.place_code(f"""
    bra.w tt_list                       | +0 0xC4CC: a0 = the tour's list
    tst.b 0x{0x10FD82:X}                | +4 0xC4A0: Z clear = it can be skipped now
    bne.s 1f
    cmpi.b #1,0x{TT_RAM:X}
    bne.s 1f
    move #0,%ccr                        | a time trial: from the start
    rts
1:  jmp 0x{prev_skip:X}
tt_list:
    tst.b 0x{0x10FD82:X}
    bne.s 1f
    cmpi.b #1,0x{TT_RAM:X}
    bne.s 1f
    tst.w 0x108086
    bne.s 1f
    lea 0x{tour2p:X},%a0                | a time trial on practice: 2P's list
    rts
1:  jmp 0x{prev_list:X}
""", why="TIME TRIAL: practice's tour without the rules ticker")
    rom.write(0xC4CC + 2, tt_tour.to_bytes(4, "big"), expect=prev_list.to_bytes(4, "big"),
              why="course tour: no rules ticker on practice in a time trial")
    rom.write(0xC4A0 + 2, (tt_tour + 4).to_bytes(4, "big"), expect=prev_skip.to_bytes(4, "big"),
              why="course tour: practice's tour can be skipped from the start in a time trial")

    # --- TIME TRIAL: a new record's initials on the GOAL! screen (the user, 2026-12-14: layout C) --------------------
    # When the GOAL! screen's wait ends (step 44's stage -6, 0xA18C - where the arcade's course table follows), a time
    # trial goes straight to its results; after a new record it first asks for the initials over the GOAL! screen:
    # NEW RECORD in the big orange font at the top, the three letters under it, the game's own letter strip (its
    # table 0xAB6C, as 0xAB1C draws it) mid-screen above the GOAL! logo, with the box and arrows of the game's entry
    # (sprites 310-315 there, copied here as E_SPR's 6 in palette 223, blank on this screen), and a countdown. Joystick
    # left / right turns the strip a letter a press (the BIOS's repeat byte 0x10FD98), A or Start picks (the strip's
    # BS takes the last letter back, as B does; END finishes), as the game's entry (0xA7A8). After 3 letters the strip
    # holds BS / END only. Time up: the letters so far (none: SNK, as the game).
    # The results then come without their NEW RECORD line (the user, 2026-12-14: entered here already).
    E_ROW = 14                          # the letter strip's top fix row (the GOAL! logo starts near row 18)
    E_SECS = 40                         # the time limit, seconds
    E_PAUSE = 40                        # frames the finished initials stay up before the results
    E_SPR = 360                         # the box and arrows' sprites (6) - 300 at first, but the GOAL! logo's sprites
                                        # can reach 300 by then (its "!" went missing, the user 2026-12-15); 360+ are
                                        # unused in play and on this screen (the zap tally is 350-353, off here)
    E_PAL = 223                         # their palette (blank on the GOAL! screen)
    NEWR_C, NEWR_R = 11, 4              # NEW RECORD
    SLOT_C, SLOT_R = 17, 7              # the 3 letters (3 columns apart), their underlines on SLOT_R + 2
    CLK_C = 30                          # the countdown's 2 digits, on the letters' rows
    dy = 8 * (E_ROW - 24)               # (the game's strip: row 24, its box at y 168, arrows at 183)

    def scb3(y, sticky, h):
        return (((496 - y) & 0x1FF) << 7) | (sticky << 6) | h
    ea = E_PAL << 8
    sprs = [  # (tile words, scb3, x) - as the game's entry, moved up
        ([0x744F, 0x7450], scb3(183 + dy, 0, 2), 112), ([0x7451, 0x7452], scb3(0, 1, 0), 0),
        ([0x70C2, 0x7453], scb3(183 + dy, 0, 2), 176), ([0x7454, 0x7455], scb3(0, 1, 0), 0),
        ([0x70C1, 0x70C1], scb3(168 + dy, 0, 2), 144), ([0x70C1, 0x70C1], scb3(0, 1, 0), 0)]   # (the box's right half: mirrored)
    spr_tab = []                        # [VRAM, word] pairs, 0 at the end
    for i, (tiles, s3, x) in enumerate(sprs):
        n = E_SPR + i
        spr_tab += [n * 64, tiles[0], n * 64 + 1, ea | (1 if i == 5 else 0), n * 64 + 2, tiles[1], n * 64 + 3, ea | (2 if i >= 4 else 0) | (1 if i == 5 else 0),
                    0x8000 + n, 0x0FFF, 0x8200 + n, s3, 0x8400 + n, x << 7]
    spr_tab.append(0)
    cells = {}
    head_cells(cells, NEWR_C, NEWR_R, "NEW")
    head_cells(cells, NEWR_C + 8, NEWR_R, "RECORD")
    for k in range(3):
        cells[(SLOT_C + 3 * k, SLOT_R + 2)] = 0x94F8
        cells[(SLOT_C + 3 * k + 1, SLOT_R + 2)] = 0x94F9
    e_text = fix_runs(cells)
    rini = rom.data.find(bytes.fromhex("43F9") + LAST_INI.to_bytes(4, "big") + bytes.fromhex("0C110041"), res)
    rdraw = rom.data.find(bytes.fromhex("7602700010313000"), rini)
    assert res < rini < rdraw < rini + 0x100, "TT entry: r_initials / r_ini_draw"
    ent = rom.place_code(f"""
    bra.w e_goal                        | +0 0xA18C: the GOAL! screen's wait over
    lea 0x{LAST_INI:X},%a1              | +4 the results' r_initials: the letters shown only
    moveq #3,%d5
    moveq #0,%d6
    jmp 0x{rdraw:X}
e_goal:
    tst.b 0x{0x10FD82:X}
    bne.w 9f
    cmpi.b #1,0x{TT_RAM:X}
    bne.w 9f
    addq.l #4,%sp                       | a time trial: out of the goal's step, as at 0x9CD4
    clr.w 0x10A898
    tst.b 0x{TT_NEW:X}
    beq.w 1f
    bsr.w e_entry
    clr.b 0x{TT_NEW:X}                  | (the results: no NEW RECORD line - entered here)
1:  jmp 0x{res:X}                       | the results (as the goal's: TRY AGAIN / EXIT)
9:  lea -0x8000(%a5),%a0                | (the instructions replaced)
    move.w 0x289C(%a5),%d0
    rts

e_entry:
    movem.l %d0-%d7/%a0-%a6,-(%sp)
    subq.l #4,%sp                       | the letters (a3)
    movea.l %sp,%a3
    move.l #0x20202020,(%a3)
    bsr.w e_vwait
    lea 0x{0x400000 + 32 * E_PAL:X},%a0 | the box's colours, at the vblank's start
    move.w #0x0000,(%a0)+
    move.w #0x7FFF,(%a0)+
    move.w #0x0999,(%a0)+
    lea 0x3C0000,%a0
    move.w #1,4(%a0)
    lea e_spr(%pc),%a2                  | the box and arrows
2:  move.w (%a2)+,%d0
    beq.w 3f
    move.w %d0,(%a0)
    nop
    move.w (%a2)+,2(%a0)
    bra.w 2b
3:  lea e_text(%pc),%a2                 | NEW RECORD, the underlines
    bsr.w e_runs
    moveq #0,%d4                        | d4 = the strip's letter (0x2B = END)
    moveq #0,%d5                        | d5 = letters entered
    move.w #{E_SECS * 60},%d7           | d7 = frames left
    bsr.w e_strip
    bsr.w e_start                       | (Start held from before: not a press)

e_loop:
    bsr.w e_clock
    bsr.w e_vwait
    bsr.w e_snd_out
    subq.w #1,%d7
    beq.w e_done
    moveq #1,%d1                        | one press, one letter (the BIOS's repeat byte: as the
    btst #3,0x10FD98                    | arcade entry's, "Initials entry: one joystick press")
    bne.s 1f
    moveq #-1,%d1
    btst #2,0x10FD98
    beq.w 5f
1:  cmpi.w #3,%d5
    bcs.s 2f
    move.w #0x55,%d0                    | 3 letters: BS / END only
    sub.w %d4,%d0
    move.w %d0,%d4
    bra.s 4f
2:  add.w %d1,%d4
    bpl.s 3f
    moveq #0x2B,%d4
3:  cmpi.w #0x2B,%d4
    ble.s 4f
    moveq #0,%d4
4:  bsr.w e_strip
    moveq #0,%d0
    bsr.w e_sound
5:  bsr.w e_start
    move.b %d0,%d3
    move.b 0x10FD97,%d2
    or.b 0x10FD9D,%d2
    btst #5,%d2                         | B: back
    bne.w e_back
    btst #4,%d2                         | A or Start: this one
    bne.s 6f
    tst.b %d3
    beq.w e_loop
6:  lea 0xABA4,%a0                      | (the game's characters)
    move.b (%a0,%d4.w),%d2
    cmpi.b #0x62,%d2
    beq.w e_back
    cmpi.b #0x65,%d2
    beq.w e_done
    cmpi.w #3,%d5
    beq.w e_loop
    move.b %d2,(%a3,%d5.w)
    bsr.w e_slot
    addq.w #1,%d5
    cmpi.w #3,%d5
    bne.s 7f
    moveq #0x2B,%d4
    bsr.w e_strip
7:  moveq #0,%d0
    bsr.w e_sound
    bra.w e_loop

e_back:
    tst.w %d5
    beq.w e_loop
    subq.w #1,%d5
    move.b #0x20,(%a3,%d5.w)
    moveq #0x20,%d2
    bsr.w e_slot
    moveq #0,%d0
    bsr.w e_sound
    bra.w e_loop

e_done:
    moveq #1,%d0
    bsr.w e_sound
    tst.w %d5                           | none: SNK
    bne.s 1f
    move.l #0x534E4B20,(%a3)
    moveq #2,%d5
0:  move.b (%a3,%d5.w),%d2
    bsr.w e_slot
    dbf %d5,0b
1:  move.w 0x108086,%d0                 | into the record, and the next entry's
    lsl.w #4,%d0
    lea 0x{TTB + 10:X},%a0
    lea 0x{LAST_INI:X},%a1
    adda.w %d0,%a0
    moveq #2,%d1
2:  move.b (%a3,%d1.w),(%a0,%d1.w)
    move.b (%a3,%d1.w),(%a1,%d1.w)
    dbf %d1,2b
    move.w #{E_PAUSE},%d7
3:  bsr.w e_vwait
    bsr.w e_snd_out
    dbf %d7,3b
    addq.l #4,%sp
    movem.l (%sp)+,%d0-%d7/%a0-%a6
    rts

e_snd_out:                              | the sounds out to the Z80, as the vblank's 0x1364 / 0x13F6 (it
    movem.l %d0-%d7/%a0-%a6,-(%sp)      | skips them while 0x10A87E is set, as on this screen: the sounds
    lea 0x108000,%a5                    | waited and all came after)
    jsr 0x137A
    move.w #200,%d0                     | (a moment between, as the vblank's other work)
0:  dbf %d0,0b
    jsr 0x13F6
    movem.l (%sp)+,%d0-%d7/%a0-%a6
    rts

e_slot:                                 | d5 = which, d2 = the letter (0x20 = none)
    movem.l %d0-%d1,-(%sp)
    move.w %d5,%d0
    move.w %d0,%d1
    add.w %d0,%d0
    add.w %d1,%d0
    addi.w #{SLOT_C},%d0
    moveq #{SLOT_R},%d1
    jsr 0x1803A
    movem.l (%sp)+,%d0-%d1
    rts

e_sound:
    movem.l %d0-%d7/%a0-%a6,-(%sp)
    lea 0x108000,%a5
    jsr 0x243C
    movem.l (%sp)+,%d0-%d7/%a0-%a6
    rts

e_strip:                                | the game's strip (0xAB1C), at row {E_ROW}
    lea 0xAB6C,%a1
    adda.w %d4,%a1
    lea 0x3C0002,%a0
    move.w #0x{0x7000 + 32 + E_ROW:X},%d0
    move.w #1,2(%a0)
    move.w #0x9400,%d1
    moveq #12,%d2
1:  move.b (%a1)+,%d1
    move.w %d0,-2(%a0)
    move.w %d1,(%a0)
    addi.w #0x10,%d1
    move.w %d1,(%a0)
    addi.w #0x20,%d0
    move.w %d0,-2(%a0)
    subi.w #0xF,%d1
    move.w %d1,(%a0)
    addi.w #0x10,%d1
    move.w %d1,(%a0)
    addi.w #0x40,%d0
    dbf %d2,1b
    rts

e_clock:                                | the seconds left, 2 big digits
    moveq #0,%d0
    move.w %d7,%d0
    addi.w #59,%d0
    divu #60,%d0
    ext.l %d0
    divu #10,%d0
    move.w #0x{0x7000 + 32 * CLK_C + SLOT_R:X},%d1
    tst.w %d0
    bne.s 0f
    move.w %d1,%d3                      | (under 10: no leading 0)
    lea 0x3C0000,%a0
    move.w #1,4(%a0)
    moveq #1,%d2
4:  move.w %d3,(%a0)
    nop
    move.w #0x00FF,2(%a0)
    move.w #0x00FF,2(%a0)
    addi.w #0x20,%d3
    dbf %d2,4b
    bra.s 5f
0:  bsr.s 1f
5:  swap %d0
    addi.w #0x40,%d1
1:  move.w %d0,%d2                      | a digit d2: tiles 0x400 + (d & 7) * 2 + (d >> 3) * 0x20
    andi.w #7,%d2
    add.w %d2,%d2
    btst #3,%d0
    beq.s 2f
    addi.w #0x20,%d2
2:  addi.w #0x9400,%d2
    lea 0x3C0000,%a0
    move.w #1,4(%a0)
    move.w %d1,(%a0)
    nop
    move.w %d2,2(%a0)
    addi.w #0x10,%d2
    move.w %d2,2(%a0)
    subi.w #0xF,%d2
    move.w %d1,%d3
    addi.w #0x20,%d3
    move.w %d3,(%a0)
    nop
    move.w %d2,2(%a0)
    addi.w #0x10,%d2
    move.w %d2,2(%a0)
    rts

e_runs:                                 | a2 = [VRAM, count - 1, words...] ... 0
    lea 0x3C0000,%a0
    move.w #32,4(%a0)
1:  move.w (%a2)+,%d1
    beq.s 3f
    move.w %d1,(%a0)
    nop
    nop
    move.w (%a2)+,%d2
2:  move.w (%a2)+,2(%a0)
    dbf %d2,2b
    bra.s 1b
3:  rts

e_start:                                | d0 = Start newly pressed (as r_start)
    move.b 0x380000,%d0
    not.b %d0
    andi.b #0x05,%d0
    move.b 0x{RAM20 + 3:X},%d1
    move.b %d0,0x{RAM20 + 3:X}
    not.b %d1
    and.b %d1,%d0
    rts

e_vwait:
    bset #7,0x104B6F
1:  tst.b 0x104B6F
    bmi.s 1b
    rts

e_spr: .word {W(spr_tab)}
e_text: .word {W(e_text)}
""", why="TIME TRIAL: a new record's initials on the GOAL! screen")
    rom.write(0xA18C, jsr(ent) + bytes.fromhex("4E71"), expect=bytes.fromhex("41ED8000302D289C"),
              why="the GOAL! screen's wait over: a time trial's initials, then its results")
    rom.write(rini, bytes.fromhex("4EF9") + (ent + 4).to_bytes(4, "big"), expect=rom.data[rini:rini + 6],
              why="time trial results: the initials already entered on the GOAL! screen")

    # --- The sound test: each music number's name on its row (the user, 2026-12-14: layout A, their names) ----------
    # Patch 170's draw_sound draws MUSIC's number with "moveq #2,d4; move.w #vram(30, 8),d0; bsr.w draw_num" (d1 = the
    # row's colour, d3 = the number from 1): a jsr in place of the first two draws the name first, in the small font
    # (0xF00 + character - '0', space 0xF10), right up against the number (16 columns from 13, padded on the left).
    # Where each plays: docs/code_map.md "Music". (The continue jingle and the other "play a tune" sounds stay
    # SOUND EFFECTs: the user, 2026-12-14.)
    MUSIC_NAMES = ["TITLE", "RANK", "SELECT", "TOUR", "PRACTICE", "NOVICE", "EXPERT", "PROFESSIONAL",
                   "PRO LAST STRETCH", "HURRY UP", "GOAL", "PRO GOAL", "MISS", "GAME OVER", "STAFF ROLL",
                   "PRO PENULTIMATE", "THE END"]
    NAME_W = 16
    assert len(MUSIC_NAMES) == len(load_patch("020_menus.py").MUSIC_LIST)
    assert all(len(n) <= NAME_W for n in MUSIC_NAMES)
    num_vram = fix_vram(30, 8)
    site = find_once(rom, bytes.fromhex("7802303C") + num_vram.to_bytes(2, "big"), "the sound test's MUSIC number")
    names_blob = "".join(n.rjust(NAME_W) for n in MUSIC_NAMES)
    mname = rom.place_code(f"""
    movem.l %d2-%d3/%a0-%a1,-(%sp)
    subq.w #1,%d3                       | d3 = the number from 1: its name
    mulu #{NAME_W},%d3
    lea m_names(%pc),%a1
    adda.w %d3,%a1
    lea 0x3C0000,%a0
    move.w #32,4(%a0)
    move.w #0x{fix_vram(30 - NAME_W - 1, 8):X},(%a0)
    nop
    nop
    moveq #{NAME_W - 1},%d2
1:  moveq #0,%d3
    move.b (%a1)+,%d3
    cmpi.b #0x20,%d3
    bne.s 2f
    move.w #0x0F10,2(%a0)
    bra.s 3f
2:  add.w %d1,%d3
    addi.w #0xF00-0x30,%d3
    move.w %d3,2(%a0)
3:  dbf %d2,1b
    movem.l (%sp)+,%d2-%d3/%a0-%a1
    moveq #2,%d4                        | (the instructions replaced)
    move.w #0x{num_vram:X},%d0
    rts
m_names: .ascii "{names_blob}"
    .even
""", why="the sound test: the music's names")
    rom.write(site, jsr(mname), expect=bytes.fromhex("7802303C") + num_vram.to_bytes(2, "big"),
              why="the sound test: MUSIC's name beside its number")

    # --- The sound test: SOUND EFFECT's number in 2 digits (the user, 2026-12-14: only 38 of them, no leading 0) ----
    sfx_old = bytes.fromhex("7803303C") + fix_vram(29, 10).to_bytes(2, "big")
    sfx_at = find_once(rom, sfx_old, "the sound test's SOUND EFFECT number")
    rom.write(sfx_at, bytes.fromhex("7802303C") + fix_vram(30, 10).to_bytes(2, "big"), expect=sfx_old,
              why="the sound test: SOUND EFFECT's number in 2 digits, as the others")

    # --- 2P CHALLENGE / TIME TRIAL: the select's music from START on their rules screen (the user, 2026-12-14: "the
    # select music should play until you get to the course"). The game plays it at the character select's set-up
    # (0xD676), which both modes skip, so the title's played on. inline_rules (bsr.w rules; tst.w d4; rts - Z set =
    # START) becomes jsr here; rts: START sends the sound test's MUSIC 03 (0x800E = 0x2028); BACK keeps the title's.
    SELECT_MUSIC = 0x800E
    # The pick sound (the user, 2026-12-14): the sound test's SOUND EFFECT 02, on picking any of the title menu's
    # four rows and START on the 2P CHALLENGE / TIME TRIAL rules screens.
    PICK_SFX = load_patch("020_menus.py").voice_lists(rom)[0][1]
    ir_tail = bytes.fromhex("4A444E754BF9001080004A39")
    ir = find_once(rom, ir_tail, "inline_rules' end (then skip250)", lo=0x0E0000) - 4
    assert rom.data[ir:ir + 2] == b"\x61\x00", "inline_rules' bsr.w rules"
    rules_at = ir + 2 + int.from_bytes(rom.data[ir + 2:ir + 4], "big", signed=True)
    sel = rom.place_code(f"""
    jsr 0x{rules_at:X}
    tst.w %d4
    bne.s 1f
    movem.l %d0-%d7/%a0-%a6,-(%sp)
    moveq #{PICK_SFX},%d0               | (the menu's pick sound, as the title menu's)
    jsr 0x243C
    move.w #0x{SELECT_MUSIC:X},%d0
    jsr 0x243C
    movem.l (%sp)+,%d0-%d7/%a0-%a6
1:  tst.w %d4
    rts
""", why="2P CHALLENGE / TIME TRIAL: the select's music from START")
    rom.write(ir, jsr(sel) + bytes.fromhex("4E75"), expect=rom.data[ir:ir + 8],
              why="the rules screen: START plays the select's music")

    # The title menu (the user, 2026-12-14): moving between its rows plays SOUND EFFECT 01, picking one 02. ARCADE's
    # pick waits for the game's start-up, which sends sound off (0x8001) the frame after: it's queued after that
    # (the vblank sends the music queue - sound off, 0x8002 - before any effect), so the sound off still stops
    # everything (a sound test's looping effect too) and the pick plays out.
    MOVE_SFX = load_patch("020_menus.py").voice_lists(rom)[0][0]
    SND_USED = 0x10EDC2                 # (spare RAM) byte: the sound test played or stopped a sound
    PICK_WAIT = 0x10EDC3                # (spare RAM) byte: ARCADE picked - its pick sound after the start's sound off
    mv_pat = bytes.fromhex("10390010FD9780390010FD9D08000000")
    mv = [a for a in find_all(rom, mv_pat, 0x0E0000, 0x100000)
          if rom.data[a + 18:a + 24] == bytes.fromhex("5339") + CURSOR20.to_bytes(4, "big")
          and rom.data[a + 28:a + 30] == bytes([0, len(MENU_ROWS) - 1])]     # (patch 020's 3-row one is there too)
    assert len(mv) == 1, "the title menu's cursor"
    mo_pat = bytes.fromhex("48E780C041F9003C000043FA")
    mo = find_once(rom, mo_pat, "the title menu's menu_off", lo=0x0E0000) + 4
    tmenu = rom.place_code(f"""
    bra.w t_move                        | +0 the cursor's input (in place of or.b 0x10FD9D,d0)
t_pick:                                 | +4 menu_off's lea 0x3C0000,a0: a row picked
    lea 0x3C0000,%a0
    tst.b 0x{CURSOR20:X}
    bne.s 1f
    st 0x{PICK_WAIT:X}                  | ARCADE: at the game's start
    rts
1:  movem.l %d0-%d7/%a0-%a6,-(%sp)
    moveq #{PICK_SFX},%d0
    jsr 0x243C
    movem.l (%sp)+,%d0-%d7/%a0-%a6
    rts
t_move:
    or.b 0x10FD9D,%d0
    btst #0,%d0                         | Up or Down: the move sound
    bne.s 1f
    btst #1,%d0
    beq.s 2f
1:  movem.l %d0-%d7/%a0-%a6,-(%sp)
    moveq #{MOVE_SFX},%d0
    jsr 0x243C
    movem.l (%sp)+,%d0-%d7/%a0-%a6
2:  rts
""", why="the title menu: its move and pick sounds")
    rom.write(mv[0] + 6, jsr(tmenu), expect=bytes.fromhex("80390010FD9D"), why="the title menu: the move sound")
    rom.write(mo, jsr(tmenu + 4), expect=bytes.fromhex("41F9003C0000"), why="the title menu: the pick sound")

    soff = rom.place_code(f"""
    move.w #0x8001,%d0                  | (as the game's start-up: sound off)
    jsr 0x243C
    tst.b 0x{PICK_WAIT:X}
    beq.s 1f
    clr.b 0x{PICK_WAIT:X}
    moveq #{PICK_SFX},%d0               | ARCADE's pick sound, after it
    jsr 0x243C
1:  rts
""", why="the game's start: ARCADE's pick sound after the sound off")
    rom.write(0xD50E, jsr(soff) + bytes.fromhex("4E714E71"), expect=bytes.fromhex("303C80014EB90000243C"),
              why="the game's start: ARCADE's pick sound")

    # The sound test (patch 170): the options play no sounds of their own, so any sound while they're up is the
    # sound test's: it marks SND_USED (0x243C's own hook, chained). B there now stops every sound (sound off, then
    # 0x8002 as the game's start does - its stop, 0x8005, was the music's only: a looping effect played on). Out of
    # the options with SND_USED, everything stops and the title's music starts again; without, the title's plays on.
    OPT_UP = 0x10EDC4                   # (spare RAM) byte: the options are up
    opt_call = find_once(rom, jsr(options20), "the title menu's OPTIONS call", lo=0x0E0000)
    sc_pat = bytes.fromhex("4EB8243C080700056700")
    ox = [a for a in find_all(rom, bytes.fromhex("4EB900C004C24EB9"), 0x0E0000, 0x100000)
          if rom.data[a + 12:a + 20] == bytes.fromhex("4E7113FC00020010")]
    assert len(ox) == 1, "patch 170's options exit"
    sc = [a for a in find_all(rom, sc_pat, ox[0], ox[0] + 0x400)     # (patch 020's old sound test has one too)
          if rom.data[a + 12:a + 20] == bytes.fromhex("303C80054EB8243C")]
    assert len(sc) == 1, "patch 170's sound test stop"
    assert rom.data[0x243C:0x243E] == b"\x4E\xF9"
    snd_next = rom.u32(0x243E)
    stest = rom.place_code(f"""
    bra.w s_any                         | +0 0x243C: any sound
    bra.w s_stop                        | +4 the sound test's B
    clr.b 0x{SND_USED:X}                | +8 the title menu's OPTIONS
    st 0x{OPT_UP:X}
    jsr 0x{options20:X}
    clr.b 0x{OPT_UP:X}
    tst.b 0x{SND_USED:X}
    beq.s 9f
    clr.b 0x{SND_USED:X}
    movem.l %d0-%d7/%a0-%a6,-(%sp)
    bsr.s all_off
    move.w #0x800C,%d0                  | MUSIC 01, the title's
    jsr 0x243C
    movem.l (%sp)+,%d0-%d7/%a0-%a6
9:  rts
s_any:
    tst.b 0x{OPT_UP:X}
    beq.s 1f
    st 0x{SND_USED:X}
1:  jmp 0x{snd_next:X}
s_stop:
all_off:
    move.w #0x8001,%d0
    jsr 0x243C
    move.w #0x8002,%d0
    jmp 0x243C
""", why="the sound test: B stops every sound; the title's music after it")
    rom.write(0x243E, stest.to_bytes(4, "big"), expect=snd_next.to_bytes(4, "big"),
              why="sounds: marked while the options are up")
    rom.write(sc[0] + 12, jsr(stest + 4) + bytes.fromhex("4E71"), expect=bytes.fromhex("303C80054EB8243C"),
              why="the sound test: B stops every sound")
    rom.write(opt_call, jsr(stest + 8), expect=jsr(options20), why="the options: the title's music again if changed")

    # Patch 190 (the course select's objects hidden until the deck) has been switched off since patch 290 (its bank
    # test aims at no object), but its two hooks still ran every frame. They're taken out of their chains: whatever
    # jumped to them now jumps where they went. (Its code stays until the pre-release clean-up, so nothing moves.)
    bank_test = find_once(rom, bytes.fromhex("0C68FFFF0004"), "patch 190's bank test (as patch 290 left it)")
    base190 = None
    for a in range(bank_test - 2, bank_test - 128, -2):
        if rom.data[a:a + 2] == b"\x60\x00" and rom.data[a + 4:a + 6] == b"\x60\x00":
            base190 = a
            break
    assert base190, "patch 190's entry table"
    hide190 = base190 + 2 + int.from_bytes(rom.data[base190 + 2:base190 + 4], "big", signed=True)
    show190 = base190 + 6 + int.from_bytes(rom.data[base190 + 6:base190 + 8], "big", signed=True)
    assert hide190 < bank_test < show190 and rom.data[hide190:hide190 + 2] == bytes.fromhex("4A39"), "patch 190's hide"
    def first_jmp(start):
        a = rom.data.find(bytes.fromhex("4EF9"), start, start + 0x80)
        assert a > 0
        return rom.u32(a + 2)
    for entry, after in ((base190, first_jmp(hide190)), (base190 + 4, first_jmp(show190))):
        refs = [a for a in find_all(rom, entry.to_bytes(4, "big"), 0, 0x100000)]
        assert len(refs) == 1, "patch 190's hook +%d: %d references" % (entry - base190, len(refs))
        rom.write(refs[0], after.to_bytes(4, "big"), expect=entry.to_bytes(4, "big"),
                  why="patch 190's switched-off hook out of its chain")

    # The power-on intro (patches 080 / 110) only at a fresh start. Patch 110 cleared its flags at every start of the
    # attract (request 2), and again at the attract's step 4 whenever the flag was left from before, so the intro
    # played after every game: a stand-in, because on the BackBit work RAM survives loading the game again and patch
    # 080's flag stayed set. A fresh start is told apart by the BIOS's request 0 (power-on, a reset, a load: the BIOS
    # calls it before request 2; after a game it calls only request 2): it sets FRESH, and request 2 clears the
    # intro's flags only then. After a game only the music's sent flag is cleared, so the title's music still starts
    # early (patch 080's attract_off). Patch 110's step-4 check is taken out of the scene chain.
    FRESH = 0x10EDC5                    # (spare RAM) byte: request 0 came, request 2 not yet
    INTRO080, MUSIC_SENT080 = 0x10EEFA, 0x10EEFB
    req0, req2 = rom.u32(0x1000), rom.u32(0x1008)
    assert rom.data[req2:req2 + 2] == b"\x60\x00"             # patch 280's: bra.w; bsr.s switch; jmp patch 110's
    r2_body = req2 + 2 + int.from_bytes(rom.data[req2 + 2:req2 + 4], "big", signed=True)
    assert rom.data[r2_body + 2:r2_body + 4] == bytes.fromhex("4EF9")
    req2_110 = rom.u32(r2_body + 4)
    assert rom.data[req2_110:req2_110 + 2] == b"\x60\x00"     # patch 110's entry table (+0 request 2, +4 scene)
    body110 = req2_110 + 2 + int.from_bytes(rom.data[req2_110 + 2:req2_110 + 4], "big", signed=True)
    after110 = first_jmp(body110)                                 # patch 020's attract start
    scene110 = rom.u32(0xE350)
    assert scene110 == req2_110 + 4, "patch 110's scene hook is the chain's first"
    s_body = scene110 + 2 + int.from_bytes(rom.data[scene110 + 2:scene110 + 4], "big", signed=True)
    scene_after = first_jmp(s_body)
    fresh = rom.place_code(f"""
    bra.w f_req0                        | +0 request 0
f_req2:                                 | +4 request 2, after patch 280's switch
    tst.b 0x{FRESH:X}
    beq.s 1f
    clr.b 0x{FRESH:X}
    jmp 0x{req2_110:X}                  | patch 110: the intro's flags cleared, then the attract
1:  tst.b 0x10FD82
    bne.s 2f
    clr.b 0x{MUSIC_SENT080:X}           | after a game: the title's music (no intro)
2:  jmp 0x{after110:X}
f_req0:
    st 0x{FRESH:X}
    jmp 0x{req0:X}
""", why="the intro: only at a fresh start")
    rom.write(0x1000, fresh.to_bytes(4, "big"), expect=req0.to_bytes(4, "big"), why="USER request 0: a fresh start")
    rom.write(r2_body + 4, (fresh + 4).to_bytes(4, "big"), expect=req2_110.to_bytes(4, "big"),
              why="USER request 2: the intro only after a fresh start")
    rom.write(0xE350, scene_after.to_bytes(4, "big"), expect=scene110.to_bytes(4, "big"),
              why="attract scenes: patch 110's stale-flag check out (the intro after every game)")

    # The TIME TRIAL entry's sounds: the GOAL! screen's entry loop runs inside the game's frame (0x10A87E set), so the
    # vblank skips its sound sending, and the entry sent the bytes itself mid-frame (e_snd_out: 0x137A, a delay loop,
    # 0x13F6). Now the vblank sends them, at its start, as patch 020's does for its menus, one byte a vblank: the
    # entry's wait (e_vwait) raises E_ON each frame. e_snd_out is left as a
    # plain rts (its code goes in the pre-release clean-up).
    E_ON = 0x10EDC6                     # (spare RAM) byte: the entry is waiting for this vblank
    OWN = 0x10EF07                      # patch 020's: its vblank sends the sounds itself while set
    ent_at = rom.u32(0xA18E)            # the GOAL! hook's jsr: the entry's code
    wait_pat = bytes.fromhex("08F9000700104B6F4A3900104B6F6BF84E75")
    ew = rom.data.find(wait_pat, ent_at, ent_at + 0x1000)
    assert ew > 0, "the entry's e_vwait"
    so_pat = bytes.fromhex("48E7FFFE4BF9001080004EB8137A303C00C851C8FFFE4EB813F6")
    so = find_once(rom, so_pat, "the entry's e_snd_out", lo=ent_at)
    vbl_prev = rom.u32(0x1294)
    esnd = rom.place_code(f"""
    bra.w e_v                           | +0 the vblank's chain
    st 0x{E_ON:X}                       | +4 the entry's wait (its bset #7,0x104B6F, then waits)
    bset #7,0x104B6F
    rts
e_v:
    tst.b 0x{E_ON:X}
    beq.s 9f
    clr.b 0x{E_ON:X}
    tst.b 0x{OWN:X}                     | (patch 020's sends them then)
    bne.s 9f
    tst.w 0x10A87E                      | (the vblank sends them itself)
    beq.s 9f
    movem.l %d0-%d7/%a0-%a6,-(%sp)
    lea 0x108000,%a5
    bsr.s one_byte
    movem.l (%sp)+,%d0-%d7/%a0-%a6
9:  jmp 0x{vbl_prev:X}
one_byte:                               | the sounds when the vblank skipped its own sending (0x10A87E set): one
    tst.w 0x10A87E                      | byte a vblank - a command's second byte if one is waiting (0x137A set
    beq.s 2f                            | bit 3 of 0x104B6F), else the next one's first. Patch 020's sent even
    btst #3,0x104B6F                    | when the vblank had (the rules screen): bytes back to back, the sound
    beq.s 1f                            | CPU lost the pick's 0x1A and took its 0x21 for a song (NOVICE)
    jmp 0x13F6
1:  jmp 0x1364
2:  rts
""", why="TIME TRIAL entry: its sounds sent by the vblank")
    rom.write(0x1294, esnd.to_bytes(4, "big"), expect=vbl_prev.to_bytes(4, "big"), why="vblank: the TT entry's sounds")
    # Patch 020's vblank sends its menus' sounds (OWN set: the options, the rules screens, the pause) as 0x13F6 then
    # 0x1364 back to back, even on a frame the vblank sent its own: now one_byte's.
    one_byte = esnd + rom.data[esnd:esnd + 0x80].find(bytes.fromhex("0839000300104B6F")) - 8
    assert one_byte > esnd and rom.data[one_byte:one_byte + 6] == bytes.fromhex("4A790010A87E"), "one_byte"
    pair = bytes.fromhex("4EB813F64EB81364")
    pair_at = find_once(rom, pair, "patch 020's menu sound sender", lo=0x0E0000)
    rom.write(pair_at, jsr(one_byte) + bytes.fromhex("4E71"), expect=pair, why="menus' sounds: one byte a vblank")
    rom.write(ew, jsr(esnd + 4) + bytes.fromhex("4E71"), expect=wait_pat[:8], why="the TT entry's wait: E_ON")
    rom.write(so, bytes.fromhex("4E754E71"), expect=so_pat[:4], why="the TT entry: no sending by hand")

    # 2P CHALLENGE's wallpaper teal ("B deep teal", picked 2026-12-15 from the 2026-12-10 swatches), as TIME TRIAL's
    # grape: its rules screen (the blue set's address in its move.l #...,PAL_SRC) and, in a 2P game, the blue set (1)
    # the wallpaper builder queues (0x1B444, after TIME TRIAL's grape hook).
    # Its lettering dark at the words' edges, light in their middles (option 2 of the user's, 2026-12-15: the old
    # shades too flat - they were 0x08FE, 0x38ED, 0x38ED, 0x08ED, 0x77DC, 0x47DC, 0x08DC, 0x67CC, 0x57CB).
    TEAL = [0x0000, 0x0000, 0x2078, 0x0055, 0x1066, 0x2078, 0x1099, 0x35A9, 0x06BA, 0x07CB, 0x77CB, 0x48DC,
            0x69DD, 0x1AED, 0x1BFE, 0x2CFF]
    blue_src = bytes.fromhex("23FC") + (0x4800C + 0x6A20).to_bytes(4, "big") + PAL_SRC.to_bytes(4, "big")
    p2_src = find_once(rom, blue_src, "2P's rules screen: its wallpaper colours", lo=0x0E0000)
    wall_prev = rom.u32(0x1B446)
    teal = rom.place_code(f"""
    jsr 0x{wall_prev:X}                 | the colours queued (and TIME TRIAL's grape)
    tst.b 0x{PLUS_OFF:X}
    bne.s 9f
    tst.b 0x{TWO_P250:X}
    beq.s 9f
    cmpi.w #1,0x108072                  | the blue set (the course select's)
    bne.s 9f
    movem.l %d0/%a0-%a1,-(%sp)
    lea teal(%pc),%a0
    lea 0x{0x102AEC + 0x200:X},%a1
    moveq #7,%d0
1:  move.l (%a0)+,(%a1)+
    dbf %d0,1b
    movem.l (%sp)+,%d0/%a0-%a1
9:  rts
teal: .word {", ".join("0x%04X" % c for c in TEAL)}
""", why="2P CHALLENGE: the wallpaper teal")
    teal_tab = teal + rom.data[teal:teal + 0x80].find(b"".join(c.to_bytes(2, "big") for c in TEAL))
    rom.write(0x1B446, teal.to_bytes(4, "big"), expect=wall_prev.to_bytes(4, "big"), why="2P CHALLENGE: the wallpaper teal")
    rom.write(p2_src + 2, teal_tab.to_bytes(4, "big"), expect=(0x4800C + 0x6A20).to_bytes(4, "big"),
              why="2P CHALLENGE's rules screen: teal")

    # TIME TRIAL's results screen: its way in. It was made for after the goal's course table, which the game reaches
    # through its screen change (black, the sprites off); the GOAL! screen's initials entry now goes straight to it,
    # so its wallpaper was built while the course still showed, in the course's colours (an orange wallpaper and a
    # half-cleared screen for a moment, seen in MAME). The results now start with the zap's black-out (dark: the black
    # cover, palettes 16-253 black, the system ROM's clear), and with the rankings' music (MUSIC 02, picked
    # 2026-12-15) - the course table that played SELECT is skipped in a time trial.
    RANK_MUSIC = 0x800D
    r_open = bytes.fromhex("13FC0001") + OWN.to_bytes(4, "big") + bytes.fromhex("4BF9001080004EB900C004C2")
    r_at = rom.data.find(r_open, res, res + 0x400)
    assert r_at > 0 and rom.data.find(r_open, r_at + 1, res + 0x400) < 0, "the results' opening"
    r_start = rom.place_code(f"""
    jsr 0x{dark:X}                      | black: the cover, the colours, the sprites cleared
    move.b #1,0x{OWN:X}                 | (the instruction replaced)
    movem.l %d0-%d7/%a0-%a6,-(%sp)
    move.w #0x{RANK_MUSIC:X},%d0
    jsr 0x243C
    movem.l (%sp)+,%d0-%d7/%a0-%a6
    rts
""", why="TIME TRIAL results: black first, the rankings' music")
    rom.write(r_at, jsr(r_start) + bytes.fromhex("4E71"), expect=r_open[:8], why="TIME TRIAL results: their way in")

    # TRY AGAIN after a goal: the game's restart (0x9A50) straight from the results showed the traffic light and the
    # clock on black for a frame before the course came in. A miss reaches the same restart after the black-out (dark)
    # - so TRY AGAIN goes through it too.
    again_jmp = bytes.fromhex("4EF900009A50")
    again_at = rom.data.find(again_jmp, res, res + 0x100)
    assert again_at > 0 and rom.data.find(again_jmp, again_at + 1, res + 0x100) < 0, "the results' TRY AGAIN"
    again = rom.place_code(f"""
    jsr 0x{dark:X}
    jmp 0x9A50
""", why="TIME TRIAL: TRY AGAIN through the black-out")
    rom.write(again_at, bytes.fromhex("4EF9") + again.to_bytes(4, "big"), expect=again_jmp, why="TRY AGAIN: black first")

    # TIME TRIAL: zaps off the clock, a zap tally on the course, the results reworked (the user's picks of the
    # mock-ups, 2026-12-15). The clock now shows the time only: a zap no longer adds its 5 s there (zap_touch's addi
    # gone) and the clock no longer flashes yellow (clk_body reads no FLASH). A run's TOTAL (the time + 5 s a zap) is
    # what ranks it: the records' +0 now holds that total (the checkpoints are the clock's, without penalties). The
    # 5:00 limit counts the clock alone.
    pen_add = bytes.fromhex("0679") + PENALTY.to_bytes(2, "big") + TT_T.to_bytes(4, "big")
    rom.write(find_once(rom, pen_add, "zap_touch's 5 s on the clock", lo=0x020000), bytes.fromhex("4E714E714E71"),
              expect=pen_add, why="TIME TRIAL: a zap's 5 s off the clock")
    flash_rd = bytes.fromhex("3039") + FLASH.to_bytes(4, "big")
    rom.write(find_once(rom, flash_rd, "clk_body's flash", lo=0x020000), bytes.fromhex("70004E714E71"),
              expect=flash_rd, why="TIME TRIAL: the clock no longer flashes on a zap")
    rec_tot = rom.place_code(f"""
    subq.w #6,%d0                       | (the instruction replaced: the clock's own time)
    move.l %d1,-(%sp)
    moveq #0,%d1
    move.w 0x{CUR_ZAPS:X},%d1
    mulu #{PENALTY},%d1
    andi.l #0xFFFF,%d0
    add.l %d1,%d0                       | the total: the time + 5 s a zap
    cmpi.l #0xFFFE,%d0
    bls.s 1f
    move.l #0xFFFE,%d0
1:  move.l (%sp)+,%d1
    tst.w -16(%a0)                      | (the instruction replaced: the record's time - a0 past the copy)
    rts
""", why="TIME TRIAL: records ranked by the total")
    for course in range(4):
        e = TTB + 16 * course
        pat = bytes.fromhex("5D404A79") + e.to_bytes(4, "big")
        rom.write(find_once(rom, pat, "a time trial record's compare", lo=0x020000), jsr(rec_tot) + bytes.fromhex("4E71"),
                  expect=pat, why="TIME TRIAL: a record's total")

    # The results: the box as tall as the course needs (its rows: the checkpoints, GOAL, ZAP PENALTIES, TOTAL),
    # centred between the heading and the menu; BEST = the course's record as it stands (this run's, when it set
    # it); this run's times white (fix palette 7, palette 6 with white letters - saved and put back) unless it set
    # the record (gold, as BEST); OUT OF TIME small and white, in TOTAL's row.
    P7_SAVE = 0x10EDC8                  # (spare RAM) 32 bytes: fix palette 7 while the results show
    WHITE_RGB = [(255, 255, 255), (255, 255, 255), (246, 246, 250), (236, 236, 244), (226, 226, 236),
                 (214, 214, 228), (200, 200, 218)]          # the white letters' colours 1-7 (the gold's shading)
    c5 = lambda v: v * 31 // 255
    white = [ng(c5(r), c5(g), c5(b)) for r, g, b in WHITE_RGB]
    nr_r0, nr_r1, nr_sc = [], [], []
    common_c, course_l, total_l, out_l = {}, [], [], []
    head_cells(common_c, 13, HEAD_R, "RESULTS")
    box_cells(common_c, MENU_C0, MENU_R0, MENU_C1, MENU_R0 + 5)
    tall_cells(common_c, MENU_C0 + 3, MENU_R0 + 1, "TRY AGAIN")
    tall_cells(common_c, MENU_C0 + 3, MENU_R0 + 3, "EXIT")
    for course in range(4):
        n = NCP[course] + 3
        h = 2 * n + 6
        r0 = BOX_R0 + (BOX_R1 - BOX_R0 + 1 - h) // 2
        nr_r0.append(r0)
        nr_r1.append(r0 + h - 1)
        nr_sc.append((((496 - 8 * (r0 + 4 - 2)) & 0x1FF) << 7) | n)   # the backing: the heads' row to the last item's
        cells = {}
        tall_cells(cells, 20 - len(NAMES[course]) // 2, r0 + 1, NAMES[course])
        small_cells(cells, TIME_C, r0 + 4, "TIME")
        small_cells(cells, BEST_C, r0 + 4, "BEST")
        labels = ["CHECKPOINT %d" % (i + 1) for i in range(NCP[course])] + ["GOAL", "ZAP PENALTIES"]
        for i, l in enumerate(labels):
            small_cells(cells, LABEL_C, r0 + 5 + 2 * i, l)
        course_l.append(fix_runs(cells))
        cells = {}
        small_cells(cells, LABEL_C, r0 + 5 + 2 * (n - 1), "TOTAL")
        total_l.append(fix_runs(cells))
        cells = {}
        small_cells(cells, 20 - 11 // 2, r0 + 5 + 2 * (n - 1), "OUT OF TIME")
        out_l.append(fix_runs({k: (v & 0x0FFF) | 0x7000 for k, v in cells.items()}))
    # the results' own code, found by its bytes
    r_numbers = rom.data.find(bytes.fromhex("3C390010808647FA"), res, res + 0x1000)
    assert r_numbers > 0, "the results' r_numbers"
    common_at = rom.data.find(b"".join((x & 0xFFFF).to_bytes(2, "big") for x in common), res, res + 0x2000)
    assert common_at > 0, "the results' r_common"
    lea_at = next(a for a in range(res, res + 0x400, 2) if rom.u16(a) == 0x45FA
                  and a + 2 + (rom.u16(a + 2) ^ 0x8000) - 0x8000 == common_at)
    assert rom.u16(lea_at + 4) == 0x6100
    r_runs = lea_at + 6 + (rom.u16(lea_at + 6) ^ 0x8000) - 0x8000
    num_at = next(a for a in range(lea_at, lea_at + 0x80, 2) if rom.u16(a) == 0x6100
                  and a + 2 + (rom.u16(a + 2) ^ 0x8000) - 0x8000 == r_numbers)
    sc_pat = bytes.fromhex("317C%04X0002" % b_scb3)
    sc_at = rom.data.find(sc_pat, res, res + 0x1000)
    assert sc_at > 0 and rom.data.find(sc_pat, sc_at + 1, res + 0x1000) < 0, "r_backing's height"
    ex_pat = bytes.fromhex("4EB900C004C241F9003C0000317C00010004")
    ex_at = rom.data.find(ex_pat, res, res + 0x1000)
    assert ex_at > 0 and rom.data.find(ex_pat, ex_at + 1, res + 0x1000) < 0, "the results' way out"
    LS = lambda lists: chr(10).join(".word %s" % W(x) for x in lists)
    nr = rom.place_code(f"""
    bra.w new_draw                      | +0 the screen (in place of r_common, the course's, NEW RECORD / OUT OF TIME)
    bra.w new_numbers                   | +4 the times (r_numbers)
    bra.w nr_scb3                       | +8 the backing's place and height (r_backing)
    jsr 0xC004C2                        | +12 the way out: the text off, palette 7 back
    movem.l %d0/%a0-%a1,-(%sp)
    lea 0x{P7_SAVE:X},%a0
    lea 0x4000E0,%a1
    moveq #7,%d0
1:  move.l (%a0)+,(%a1)+
    dbf %d0,1b
    movem.l (%sp)+,%d0/%a0-%a1
    rts

new_draw:                               | (at the vblank's start)
    movem.l %d0-%d7/%a0-%a4,-(%sp)
    lea 0x4000E0,%a0                    | palette 7 saved, then palette 6 with white letters
    lea 0x{P7_SAVE:X},%a1
    moveq #7,%d0
1:  move.l (%a0)+,(%a1)+
    dbf %d0,1b
    lea 0x4000C0,%a0
    lea 0x4000E0,%a1
    moveq #7,%d0
1:  move.l (%a0)+,(%a1)+
    dbf %d0,1b
    lea nd_white(%pc),%a0
    lea 0x4000E2,%a1
    moveq #6,%d0
1:  move.w (%a0)+,(%a1)+
    dbf %d0,1b
    lea nd_common(%pc),%a2
    jsr 0x{r_runs:X}
    move.w 0x108086,%d0                 | the box: columns 2-37, rows r0-r1
    lea nd_tab(%pc),%a1
    moveq #0,%d6
    move.b (%a1,%d0.w),%d6
    moveq #0,%d7
    move.b 8(%a1,%d0.w),%d7
    lea 0x3C0000,%a0
    move.w #1,4(%a0)
    moveq #2,%d3
2:  lea nd_mid(%pc),%a1
    cmpi.w #2,%d3
    bne.s 3f
    lea nd_left(%pc),%a1
    bra.s 4f
3:  cmpi.w #37,%d3
    bne.s 4f
    lea nd_right(%pc),%a1
4:  move.w %d3,%d1
    lsl.w #5,%d1
    add.w %d6,%d1
    addi.w #0x7000,%d1
    move.w %d1,(%a0)
    nop
    nop
    move.w (%a1),2(%a0)                 | the top
    move.w %d6,%d2
    addq.w #1,%d2
5:  cmp.w %d7,%d2
    bcc.s 6f
    move.w %d2,%d1                      | the sides: odd rows from the top 2(a1), even 4(a1)
    sub.w %d6,%d1
    andi.w #1,%d1
    add.w %d1,%d1
    neg.w %d1
    addq.w #4,%d1
    move.w (%a1,%d1.w),2(%a0)
    addq.w #1,%d2
    bra.s 5b
6:  move.w 6(%a1),2(%a0)                | the bottom
    addq.w #1,%d3
    cmpi.w #37,%d3
    bls.s 2b
    move.w 0x108086,%d0                 | the course's text, then TOTAL or OUT OF TIME
    lsl.w #2,%d0
    lea nd_course(%pc),%a1
    move.l (%a1,%d0.w),%a2
    jsr 0x{r_runs:X}
    lea nd_total(%pc),%a1
    tst.b 0x{RES_OUT:X}
    beq.s 7f
    lea nd_out(%pc),%a1
7:  move.l (%a1,%d0.w),%a2
    jsr 0x{r_runs:X}
    movem.l (%sp)+,%d0-%d7/%a0-%a4
    rts

nr_scb3:                                | a0 = the port, at sprite {SPR_B}'s height word
    move.w 0x108086,%d0
    add.w %d0,%d0
    move.w nd_sc(%pc,%d0.w),2(%a0)
    rts
nd_sc: .word {W(nr_sc)}

new_numbers:                            | the rows: this run's TIME, the record's BEST
    movem.l %d0-%d7/%a0-%a4,-(%sp)
    move.w 0x108086,%d0
    move.w %d0,%d1
    lsl.w #4,%d1
    lea 0x{TTB:X},%a4                   | a4 = the course's record (as it stands)
    adda.w %d1,%a4
    lea nd_tab(%pc),%a1
    moveq #0,%d7
    move.b (%a1,%d0.w),%d7
    addq.w #5,%d7                       | d7 = the row
    moveq #0,%d6
    move.b 4(%a1,%d0.w),%d6             | d6 = checkpoints
    move.w 0x{CUR_ZAPS:X},%d0           | d3 = this run's total
    bsr.w nn_pen
    moveq #0,%d3
    move.w 0x{TT_T:X},%d3
    add.l %d0,%d3
    cmpi.l #0xFFFE,%d3
    bls.s 1f
    move.l #0xFFFE,%d3
1:  move.w #0x7000,%d5                  | d5 = TIME's palette: white, gold if this run set the record
    tst.b 0x{RES_OUT:X}
    bne.s 2f
    tst.w 0x{OLD:X}
    beq.s 1f
    cmp.w 0x{OLD:X},%d3
    bcc.s 2f
1:  move.w #0x6000,%d5
2:  lea 0x{CUR_SPL:X},%a2
    lea 2(%a4),%a3
    moveq #0,%d4
3:  cmp.w %d6,%d4                       | the checkpoints
    bcc.s 5f
    moveq #-1,%d0
    cmp.w 0x{PREV_ZONE:X},%d4
    bcc.s 4f
    move.w (%a2),%d0
4:  moveq #{TIME_C},%d1
    bsr.w nn_time
    moveq #-1,%d0
    tst.w (%a4)
    beq.s 41f
    move.w (%a3),%d0
41: bsr.w nn_best
    addq.l #2,%a2
    addq.l #2,%a3
    addq.w #2,%d7
    addq.w #1,%d4
    bra.s 3b
5:  moveq #-1,%d0                       | GOAL: the time without the zaps
    tst.b 0x{RES_OUT:X}
    bne.s 6f
    move.w 0x{TT_T:X},%d0
6:  moveq #{TIME_C},%d1
    bsr.w nn_time
    moveq #-1,%d0
    tst.w (%a4)
    beq.s 61f
    move.w 8(%a4),%d0
    bsr.w nn_pen
    move.w (%a4),%d1
    sub.w %d0,%d1
    move.w %d1,%d0
61: bsr.w nn_best
    addq.w #2,%d7
    move.w 0x{CUR_ZAPS:X},%d0           | ZAP PENALTIES
    bsr.w nn_pen
    moveq #{TIME_C},%d1
    bsr.w nn_time
    moveq #-1,%d0
    tst.w (%a4)
    beq.s 71f
    move.w 8(%a4),%d0
    bsr.w nn_pen
71: bsr.w nn_best
    addq.w #2,%d7
    tst.b 0x{RES_OUT:X}                 | TOTAL (out of time: OUT OF TIME there instead)
    bne.s 8f
    move.w %d3,%d0
    moveq #{TIME_C},%d1
    bsr.w nn_time
    moveq #-1,%d0
    tst.w (%a4)
    beq.s 81f
    move.w (%a4),%d0
81: bsr.w nn_best
8:  tst.w (%a4)                         | the record's initials, after BEST
    beq.s 9f
    move.w 0x108086,%d0
    lea nd_tab(%pc),%a1
    moveq #0,%d1
    move.b (%a1,%d0.w),%d1
    addi.w #0x{0x7000 + 32 * (BEST_C + 5) + 4:X},%d1
    lea 0x3C0000,%a0
    move.w #32,4(%a0)
    move.w %d1,(%a0)
    lea 10(%a4),%a1
    moveq #2,%d2
91: moveq #0,%d0
    move.b (%a1)+,%d0
    addi.w #0x6F00 - 0x30,%d0
    move.w %d0,2(%a0)
    dbf %d2,91b
9:  movem.l (%sp)+,%d0-%d7/%a0-%a4
    rts

nn_pen:                                 | d0.w = zaps -> d0.l = their 5 s each, frames (at most 0xFFFE)
    andi.l #0xFFFF,%d0
    mulu #{PENALTY},%d0
    cmpi.l #0xFFFE,%d0
    bls.s 1f
    move.l #0xFFFE,%d0
1:  rts

nn_best:                                | d0 = frames (-1 none): in BEST's column, gold
    move.w %d5,-(%sp)
    move.w #0x6000,%d5
    moveq #{BEST_C},%d1
    bsr.s nn_time
    move.w (%sp)+,%d5
    rts

nn_time:                                | d0 = frames (-1 none), d1 = column, d7 = row, d5 = palette: M:SS.T
    lsl.w #5,%d1
    add.w %d7,%d1
    addi.w #0x7000,%d1
    lea 0x3C0000,%a0
    move.w #32,4(%a0)
    move.w %d1,(%a0)
    cmpi.w #-1,%d0
    bne.s 1f
    moveq #5,%d2
0:  move.w #0x6EC0,2(%a0)
    dbf %d2,0b
    rts
1:  cmpi.w #35994,%d0                   | (9:59.9 at most)
    bls.s 2f
    move.w #35994,%d0
2:  andi.l #0xFFFF,%d0
    divu #6,%d0                         | tenths
    andi.l #0xFFFF,%d0
    divu #600,%d0                       | minutes, tenths left
    move.w %d0,%d2
    bsr.s nn_dig
    move.w #0x0F0A,%d2                  | :
    or.w %d5,%d2
    move.w %d2,2(%a0)
    swap %d0
    andi.l #0xFFFF,%d0
    divu #100,%d0                       | the seconds' tens
    move.w %d0,%d2
    bsr.s nn_dig
    swap %d0
    andi.l #0xFFFF,%d0
    divu #10,%d0
    move.w %d0,%d2
    bsr.s nn_dig
    move.w #0x0EFD,%d2                  | .
    or.w %d5,%d2
    move.w %d2,2(%a0)
    swap %d0
    move.w %d0,%d2
nn_dig:                                 | d2 = a digit
    addi.w #0x0F00,%d2
    or.w %d5,%d2
    move.w %d2,2(%a0)
    rts

nd_tab: .byte {", ".join(str(v) for v in nr_r0 + NCP + nr_r1)}
    .even
nd_left: .word 0x65EE, 0x6601, 0x6611, 0x65FE
nd_right: .word 0x6600, 0x6602, 0x6612, 0x6610
nd_mid: .word 0x65EF, 0x6EC0, 0x6EC0, 0x65FF
nd_white: .word {W(white)}
nd_course: .long {", ".join("nd_c%d" % i for i in range(4))}
nd_total: .long {", ".join("nd_t%d" % i for i in range(4))}
nd_out: .long {", ".join("nd_o%d" % i for i in range(4))}
nd_common: .word {W(common_c and fix_runs(common_c))}
{"".join("nd_c%d: .word %s%snd_t%d: .word %s%snd_o%d: .word %s%s" % (i, W(course_l[i]), chr(10), i, W(total_l[i]), chr(10), i, W(out_l[i]), chr(10)) for i in range(4))}
""", why="TIME TRIAL results: the box to the course's size, TOTAL, white times")
    rom.write(lea_at, jsr(nr) + bytes([0x60, num_at - (lea_at + 8)]), expect=rom.data[lea_at:lea_at + 8],
              why="TIME TRIAL results: the new screen")
    rom.write(r_numbers, bytes.fromhex("4EF9") + (nr + 4).to_bytes(4, "big"), expect=bytes.fromhex("3C3900108086"),
              why="TIME TRIAL results: the new rows")
    rom.write(sc_at, jsr(nr + 8), expect=sc_pat, why="TIME TRIAL results: the backing to the box")
    rom.write(ex_at, jsr(nr + 12), expect=ex_pat[:6], why="TIME TRIAL results: palette 7 back on the way out")

    # The zap tally: ZAPS n under the clock while a time trial plays (step 36), in sprites 350-353 (unused in play:
    # a census of several courses, 2026-12-15) so it can shake: a zap (FLASH, 60 frames) shakes it side to side for
    # TALLY_SHAKE and blinks it red (6 frames red, 6 gold). Its colours are palette 10 (the clock's old yellow flash -
    # unused in play; zap_vbl loads it each frame while a time trial plays): 1-7 gold (the results' letters), 8-13
    # and 15 red. Drawn at the vblank's start, only when the main loop isn't busy (it may be using the VRAM's port).
    TALLY = 0x10EDC7                    # (spare RAM) byte: the tally is up
    TALLY_SPR, TALLY_X, TALLY_Y = 350, 240, 48      # first sprite; ZAPS' left (px); the row's top (px)
    TALLY_SHAKE = [2, -2, 2, -2, 1, -1, 1, -1, 1, 0, -1, 0]     # px left / right, 2 frames each
    TALLY_RED = 6                       # frames a blink step (red, then gold)
    GOLD_RGB = [(255, 255, 255), (255, 233, 22), (255, 217, 14), (255, 190, 14), (255, 169, 8), (255, 152, 8),
                (255, 117, 0)]
    RED_RGB = [(255, 255, 255), (255, 120, 120), (255, 96, 96), (255, 72, 72), (240, 48, 48), (224, 32, 32),
               (200, 16, 16)]
    tpal = [0] * 16
    for i, (g, r) in enumerate(zip(GOLD_RGB, RED_RGB)):
        tpal[1 + i] = ng(*map(c5, g))
        tpal[[8, 9, 10, 11, 12, 13, 15][i]] = ng(*map(c5, r))
    red_of = {i + 1: c for i, c in enumerate([8, 9, 10, 11, 12, 13, 15])}

    def glyphs(chars, red):
        px = [[0] * 16 for _ in range(16)]
        for k, ch in enumerate(chars):
            g = rom.fix_tile(0xF00 + ord(ch) - 0x30)
            for y in range(8):
                for x in range(8):
                    v = g[y][x]
                    px[y][8 * k + x] = red_of.get(v, v) if red else v
        t = rom.add_sprite_tile(px, why="the zap tally: " + chars)
        return [t & 0xFFFF, (10 << 8) | ((t >> 16) << 4)]
    ttab = []
    for red in (False, True):
        for chars in ["ZA", "PS"] + [str(d) for d in range(10)]:
            ttab += glyphs(chars, red)
    yellow_b = b"".join(c.to_bytes(2, "big") for c in yellow)
    yel_at = find_once(rom, yellow_b, "zap_vbl's yellow", lo=0x020000)
    rom.write(yel_at, b"".join(c.to_bytes(2, "big") for c in tpal), expect=yellow_b,
              why="palette 10 in a time trial: the zap tally's gold and red")
    t_scb3 = (((496 - TALLY_Y) & 0x1FF) << 7) | 1
    tv_prev = rom.u32(0x1294)
    tv_src = f"""
    tst.b 0x{PLUS_OFF:X}
    bne.w 9f
    tst.w 0x10A87E                      | (the main loop busy: the port may be in use)
    bne.w 9f
    movem.l %d0-%d4/%a0-%a1,-(%sp)
    lea 0x3C0000,%a0
    move.w 4(%a0),-(%sp)                | (the port's step, put back after)
    cmpi.b #1,0x{TT_RAM:X}
    bne.w 7f
    cmpi.w #8,0x102960
    bne.w 7f
    cmpi.w #36,0x10806C
    bne.w 7f
    st 0x{TALLY:X}
    moveq #0,%d2                        | d2 = the shake (px), d3 = gold 0 / red {12 * 4}
    moveq #0,%d3
    move.w 0x{FLASH:X},%d0
    beq.s 3f
    moveq #{FLASH_LEN},%d1
    sub.w %d0,%d1                       | frames since the zap
    bmi.s 3f
    move.w %d1,%d0
    lsr.w #1,%d0
    cmpi.w #{len(TALLY_SHAKE)},%d0
    bcc.s 1f
    lea tv_shake(%pc),%a1
    move.b (%a1,%d0.w),%d2
    ext.w %d2
1:  andi.l #0xFFFF,%d1
    divu #{TALLY_RED},%d1
    btst #0,%d1
    bne.s 3f
    moveq #{12 * 4},%d3
3:  lea tv_tiles(%pc),%a1
    adda.w %d3,%a1
    move.w #1,4(%a0)
    move.w #{64 * TALLY_SPR},(%a0)      | ZA
    nop
    move.w (%a1),2(%a0)
    move.w 2(%a1),2(%a0)
    move.w #{64 * (TALLY_SPR + 1)},(%a0)    | PS
    nop
    move.w 4(%a1),2(%a0)
    move.w 6(%a1),2(%a0)
    move.w 0x{CUR_ZAPS:X},%d0           | the count: tens (if any), units
    cmpi.w #99,%d0
    bls.s 4f
    moveq #99,%d0
4:  andi.l #0xFFFF,%d0
    divu #10,%d0
    move.w %d0,%d4                      | d4 = tens
    swap %d0                            | d0 = units
    lsl.w #2,%d0
    move.w #{64 * (TALLY_SPR + 3)},(%a0)
    nop
    move.w 8(%a1,%d0.w),2(%a0)
    move.w 10(%a1,%d0.w),2(%a0)
    move.w %d4,%d0
    lsl.w #2,%d0
    move.w #{64 * (TALLY_SPR + 2)},(%a0)
    nop
    move.w 8(%a1,%d0.w),2(%a0)
    move.w 10(%a1,%d0.w),2(%a0)
    move.w #{0x8000 + TALLY_SPR},(%a0)  | full size
    nop
    moveq #3,%d0
5:  move.w #0x0FFF,2(%a0)
    dbf %d0,5b
    move.w #{0x8200 + TALLY_SPR},(%a0)  | the row; the tens shown only from 10
    nop
    move.w #0x{t_scb3:04X},2(%a0)
    move.w #0x{t_scb3:04X},2(%a0)
    moveq #0,%d0
    tst.w %d4
    beq.s 6f
    move.w #0x{t_scb3:04X},%d0
6:  move.w %d0,2(%a0)
    move.w #0x{t_scb3:04X},2(%a0)
    move.w #{0x8400 + TALLY_SPR},(%a0)  | the places (and the shake)
    nop
    move.w #{TALLY_X},%d0
    add.w %d2,%d0
    lsl.w #7,%d0
    move.w %d0,2(%a0)
    move.w #{TALLY_X + 16},%d0
    add.w %d2,%d0
    lsl.w #7,%d0
    move.w %d0,2(%a0)
    move.w #{TALLY_X + 40},%d0          | tens
    add.w %d2,%d0
    move.w %d0,%d1
    lsl.w #7,%d0
    move.w %d0,2(%a0)
    tst.w %d4                           | units: after the tens, or in their place
    beq.s 61f
    addq.w #8,%d1
61: lsl.w #7,%d1
    move.w %d1,2(%a0)
    bra.s 8f
7:  tst.b 0x{TALLY:X}                   | not playing: the tally off
    beq.s 8f
    clr.b 0x{TALLY:X}
    move.w #1,4(%a0)
    move.w #{0x8200 + TALLY_SPR},(%a0)
    nop
    moveq #3,%d0
71: move.w #0,2(%a0)
    dbf %d0,71b
8:  move.w (%sp)+,4(%a0)
    movem.l (%sp)+,%d0-%d4/%a0-%a1
9:  jmp 0x{tv_prev:X}
tv_shake: .byte {", ".join(str(v & 0xFF) for v in TALLY_SHAKE)}
    .even
tv_tiles: .word {W(ttab)}
"""
    tv = rom.place_code(tv_src, why="TIME TRIAL: the zap tally")
    rom.write(0x1294, tv.to_bytes(4, "big"), expect=tv_prev.to_bytes(4, "big"), why="vblank: the zap tally")

    # TIME TRIAL on PRACTICE: out of time skipped the results. A practice miss ends at 0x97BA (after its last
    # animation, state -10 at 0x9754): practice over, on to the course select (step 20 at 0x98E4) - it never reaches
    # the try taken (0x99AE) where res_miss shows OUT OF TIME. In a time trial the clock at 5:00 there goes to res_miss
    # too (its TRY AGAIN returns to the restart 0x9A50, EXIT to the title).
    po_old = bytes.fromhex("4A790010E342")
    assert rom.data[0x97BA:0x97C0] == po_old
    po = rom.place_code(f"""
    tst.b 0x{PLUS_OFF:X}
    bne.s 9f
    cmpi.b #1,0x{TT_RAM:X}
    bne.s 9f
    cmpi.w #{LIMIT},0x{TT_T:X}
    bcs.s 9f
    jmp 0x{res + 4:X}                   | res_miss: OUT OF TIME, the results
9:  tst.w 0x10E342                      | (the instruction replaced: its flags)
    rts
""", why="TIME TRIAL: practice out of time to the results")
    rom.write(0x97BA, jsr(po), expect=po_old, why="a practice miss's end: in a time trial at 5:00, the results")

    # ...and its announcer: a miss's fall (0x96C8) says "out of time" (sound 0x24 with the time-up flag 0x10A85C)
    # or its other line (0x26) only off practice (tst.w 0x86(a5) at 0x9720). In a time trial a time-up says it on
    # practice too.
    vo_old = bytes.fromhex("4A6D00866700002A")   # tst.w 0x86(a5); beq.w 0x9750
    assert rom.data[0x9720:0x9728] == vo_old
    vo = rom.place_code(f"""
    tst.b 0x{PLUS_OFF:X}
    bne.s 9f
    cmpi.b #1,0x{TT_RAM:X}
    bne.s 9f
    tst.w 0x10A85C                      | a time trial's time up: Z clear - the line
    beq.s 9f
    rts
9:  tst.w 0x108086                      | (the instruction replaced: practice = Z set, no line)
    rts
""", why="TIME TRIAL: practice's time up announced")
    rom.write(0x9720, jsr(vo) + bytes([0x67, 0x9750 - 0x9728]), expect=vo_old,
              why="a miss's fall: the time-up line on practice in a time trial")

    # A squeeze that would zap: further out. A rod wedged where nothing within PUSH_RADII is free (novice's slot
    # reel by the 777 machine, the user's new_73: standing still, zapped again every time COOL ran out) - when a touch
    # would cost a zap and the push found nowhere, the nearest spot FAR_RADII px away (8 directions) clear of the
    # things and the walls, with nothing on the way there (walls or things, every 4 px past the first 8): the rod
    # goes there, the one zap taken.
    # The spot also FAR_MARGIN px clear of the things each way (not a passing gap between a reel's symbols - the
    # first try landed in one and was carried on to the next zap). (A few frames' work at most, only at such a zap.)
    FAR_MARGIN = 12
    FAR_RADII = [24, 32, 40, 48]        # px out, nearest first
    FAR_TESTS = 400                     # the push's test budget for this search
    t_hits = [a for a in find_all(rom, bytes.fromhex("70015379") + BUDGET.to_bytes(4, "big"), 0x020000)
              if rom.u16(a - 8) == 0x6100 and rom.u16(a - 4) == 0x6600]
    assert len(t_hits) == 1, "the push's test / testw"
    p_test, p_testw = t_hits[0] - 8, t_hits[0]
    p_testl = p_test + 2 + (rom.u16(p_test + 2) ^ 0x8000) - 0x8000
    z_pat = bytes.fromhex("4EB9") + push.to_bytes(4, "big") + bytes.fromhex("4A79") + COOL.to_bytes(4, "big")
    z_sites = find_all(rom, z_pat, 0x020000)
    assert len(z_sites) == 4, "the zap sites' push calls"
    far_tab = []
    for r in FAR_RADII:
        for dx, dy in dirs:
            far_tab += [dx, dy, r]
    zw = rom.place_code(f"""
    jsr 0x{push:X}
    tst.w %d0                           | placed: done
    beq.w 9f
    tst.w 0x{COOL:X}                    | no zap coming: leave it to the push
    bne.w 9f
    movem.l %d0-%d7/%a0-%a6,-(%sp)
    lea 0x108000,%a5
    move.w 0x108EA4,%d0                 | the rod's object
    lsl.w #7,%d0
    lea 0x100000,%a3
    adda.w %d0,%a3
    move.w 0x108EA6,%d6                 | from where it is
    move.w 0x108EAA,%d7
    move.w #{FAR_TESTS},0x{BUDGET:X}
    lea zw_tab(%pc),%a4
    moveq #{len(far_tab) // 3 - 1},%d4
1:  movem.w (%a4)+,%d2-%d3/%d5          | (dx, dy), r
    move.w %d2,%d0                      | the spot: clear of the things and the walls?
    muls %d5,%d0
    add.w %d6,%d0
    move.w %d0,12(%a3)
    move.w %d3,%d0
    muls %d5,%d0
    add.w %d7,%d0
    move.w %d0,14(%a3)
    jsr 0x{p_test:X}
    bne.w 5f
    lea zw_m(%pc),%a2                   | a margin clear of the things
    moveq #3,%d1
6:  move.w 12(%a3),-(%sp)
    move.w 14(%a3),-(%sp)
    move.w (%a2)+,%d0
    add.w %d0,12(%a3)
    move.w (%a2)+,%d0
    add.w %d0,14(%a3)
    move.w %d1,-(%sp)
    jsr 0x{p_testl:X}
    sne %d0                             | (touching)
    move.w (%sp)+,%d1
    move.w (%sp)+,14(%a3)
    move.w (%sp)+,12(%a3)
    tst.b %d0
    bne.s 5f
    dbf %d1,6b
    moveq #8,%d1                        | nothing on the way (walls or things): every 4 px from 8 px out (the
2:  cmp.w %d5,%d1                       | first 8: the edge it's pressed on) - not out through a cage's bar
    bcc.s 4f                            | (expert's cart, the user's cart1: walls only were checked)
    move.w %d2,%d0
    muls %d1,%d0
    add.w %d6,%d0
    move.w %d0,12(%a3)
    move.w %d3,%d0
    muls %d1,%d0
    add.w %d7,%d0
    move.w %d0,14(%a3)
    jsr 0x{p_test:X}
    bne.s 5f
    addq.w #4,%d1
    bra.s 2b
4:  move.w %d2,%d0                      | there
    muls %d5,%d0
    add.w %d6,%d0
    move.w %d3,%d1
    muls %d5,%d1
    add.w %d7,%d1
    move.w %d0,12(%a3)
    move.w %d1,14(%a3)
    move.w %d0,0xEA6(%a5)               | (a5 = 0x108000)
    move.w %d1,0xEAA(%a5)
    move.w %d0,0xEAE(%a5)
    move.w %d1,0xEB0(%a5)
    clr.w 0x{SQZ:X}                     | a free spot: not squeezed - the push works again next frame (the
    nop                                 | push's SQZ_LEN frames of no search let expert's cart bar slide over
    bra.s 8f                            | the rod, the user's cart1)
5:  dbf %d4,1b
    move.w %d6,12(%a3)                  | nowhere: as it was
    move.w %d7,14(%a3)
8:  movem.l (%sp)+,%d0-%d7/%a0-%a6
9:  rts
zw_m: .word {FAR_MARGIN}, 0, -{FAR_MARGIN}, 0, 0, {FAR_MARGIN}, 0, -{FAR_MARGIN}
zw_tab: .word {", ".join(str(v) for v in far_tab)}
""", why="TIME TRIAL: a squeeze that would zap - out further")
    for a in z_sites:
        rom.write(a, jsr(zw), expect=z_pat[:6], why="a zap site's push: out further when squeezed")

    # The zap tally drawn by the main loop, not the vblank: in a busy stretch (expert after its first checkpoint) the
    # main loop runs past the vblank, which then skipped the tally every frame - after a screen change cleared the
    # sprites it never came back (the user, 2026-12-15, new_75). The main loop's own call (0x1066: the port is ours
    # there) draws it now; the vblank's is skipped (a bra over its busy check).
    assert rom.data[tv + 10:tv + 16] == bytes.fromhex("4A790010A87E") and rom.u16(tv + 16) == 0x6600
    t9 = tv + 18 + (rom.u16(tv + 18) ^ 0x8000) - 0x8000
    rom.write(tv + 10, bytes.fromhex("6000") + (t9 - (tv + 12)).to_bytes(2, "big") + bytes.fromhex("4E714E714E71"),
              expect=rom.data[tv + 10:tv + 20], why="the zap tally: not in the vblank")
    tm_prev = rom.u32(0x1068)
    tm_src = tv_src.replace("    tst.w 0x10A87E                      | (the main loop busy: the port may be in use)\n    bne.w 9f\n", "", 1)
    tm_src = tm_src.replace("9:  jmp 0x%X" % tv_prev, "9:  jmp 0x%X" % tm_prev, 1)
    assert tm_src.count("0x10A87E") == 0 and ("jmp 0x%X" % tm_prev) in tm_src
    tm = rom.place_code(tm_src, why="TIME TRIAL: the zap tally, from the main loop")
    rom.write(0x1068, tm.to_bytes(4, "big"), expect=tm_prev.to_bytes(4, "big"), why="the main loop: the zap tally")

    # --- The cut 1UPs, restored: Novice's COMPLETE TRIPLE WINDMILL (the user, 2026-12-15) --------------------------
    # The game has the switch actions (area codes 0x70 clear, 0x72-0x7C six spots - sound 5 and a mark at
    # 0x10A8BC + 2n, 0x7E all six marked: the bonus flag 0x10A8B8 and 0x10A8BA bit 1) and Novice zone 1's bonus scene
    # (0x12DA0, a try), but no course places those areas. Novice's area list (ROM 0x8C6FC, copied to 0x10A364 at a
    # zone / try start by 0x1C1A8) gets them in a longer copy here: six spots placed by the user across the three
    # windmills, START (clears the marks) at the windmills' left entrance, CHECK at their top-right exit. An area
    # fires once a try (+12 bit 15); the first area matching the rod wins, so these go last (START just right of the
    # entrance's voice line, area 23). Not on the cabinet nor in a time trial.
    # The marks are drawn by tools/probes/bonus_spots.lua (MAME only) - in the game they're unseen.
    # An area fires when the rod's (x + 22, y + 22) is in (ax .. ax + w + 22, ay .. ay + h + 22); the ring is drawn
    # at (x + 12, y - 4) - so ring-centred: x from ax - 10 to ax + w + 12, y from ay - 26 to ay + h - 4.
    # Placed by the user on a map (scratchpad placer page, 2026-12-15) - all in the rod ring's centre, world px:
    WM_SPOTS = [(1413, 216), (1519, 214), (1648, 504), (1713, 372), (1638, 140), (1772, 174)]   # the six spots
    WM_SPOT = 12                            # px: the ring's centre within this of a spot's (each way) touches it
    WM_START = (1335, 174, 1357, 346)       # x from, y from, x to, y to: the left entrance (clears the spots)
    WM_CHECK = (1805, 184, 1831, 290)       # the top-right exit (all six touched: the bonus)
    # Expert's STRAIGHT ROUTE!! IN ZIGZAG COURSE (zone 1, the cages' zigzag): the game's own actions - 0x60 START
    # (the six heights set apart), 0x62-0x6C gates (each notes the rod's height, 0x108EAA, at 0x10A8BC + 2n), 0x6E
    # CHECK (0x20FDE: every gate's height within 8 px of the first - pays the zone's scene, 0x12DE8). Six full-height
    # gates across the zigzag at the user's places: keep the rod level while the cage zigzags. (The user tried "touch
    # six gates placed high and low" first, then picked the straight line, 2026-12-15.) START sits just left of area
    # 23 (1590, 820: the game's own, which would win over it).
    EX_TOL = 12                             # px: every gate's height within this of the first's (the game's: 8)
    EX_GATES = [(x, 794, x + 22, 976) for x in (1614, 1647, 1687, 1727, 1767, 1806)]   # ring boxes, as WM_START
    EX_START = (1557, 794, 1579, 976)
    EX_CHECK = (1858, 810, 1952, 956)        # the corridor up from the cages, under area 24 (its sign; it would win)
    # 0x20FDE's tests: 8 -> EX_TOL, and its last (gate 5 against 6) against gate 1 like the rest. The cabinet never
    # runs it (no course of its places a 0x6E area).
    for k, at in enumerate((0x21002, 0x21014, 0x21026, 0x21038, 0x2104A)):
        rom.write(at, bytes.fromhex("0C40") + EX_TOL.to_bytes(2, "big"), expect=bytes.fromhex("0C400008"),
                  why="the straight route's check: %d px" % EX_TOL)
    rom.write(0x21040, bytes.fromhex("3001"), expect=bytes.fromhex("3005"),
              why="the straight route's check: gate 6 against gate 1")
    def ring_area(x0, y0, x1, y1):          # the ring's box -> area (x, y, w, h)
        return (x0 + 10, y0 + 26, x1 - x0 - 22, y1 - y0 - 22)
    def longer(table, start, boxes, check, base):
        old = bytearray()
        a = table
        while rom.u16(a) < 0x8000:
            old += rom.data[a:a + 16]
            a += 16
        n0 = len(old) // 16
        recs = [(*ring_area(*start), base)]
        recs += [(*ring_area(*b), base + 2 + 2 * k) for k, b in enumerate(boxes)]
        recs.append((*ring_area(*check), base + 14))
        new = bytes(old)
        for i, (x, y, w, h, code) in enumerate(recs):
            assert w >= 0 and h >= 0
            new += b"".join((v & 0xFFFF).to_bytes(2, "big") for v in (n0 + i, x, y, w, h, -1, 0, code))
        return new + b"\xff\xff"
    nov, exp = 0x8C6FC, 0x8C99A
    wm_new = longer(nov, WM_START, [(sx - WM_SPOT, sy - WM_SPOT, sx + WM_SPOT, sy + WM_SPOT) for sx, sy in WM_SPOTS],
                    WM_CHECK, 0x70)
    ex_new = longer(exp, EX_START, EX_GATES, EX_CHECK, 0x60)
    # 2P CHALLENGE: arcade mode's secret 1UPs aren't there - nor the slot machine's (area code 0x34, made 0x8000:
    # no action), the user's call 2026-12-15
    n2p = bytearray()
    a = nov
    while rom.u16(a) < 0x8000:
        n2p += rom.data[a:a + 16]
        a += 16
    n2p += b"\xff\xff"
    slots = [i for i in range(0, len(n2p) - 2, 16) if n2p[i + 14:i + 16] == b"\x00\x34"]
    assert len(slots) == 1, "Novice's slot machine area"
    n2p[slots[0] + 14:slots[0] + 16] = b"\x80\x00"
    wm = rom.place_code(f"""
    lea 0x10A364,%a1                    | (the instructions replaced)
    movea.l 0x108BB4,%a0
    tst.b 0x{PLUS_OFF:X}
    bne.s 9f
    tst.b 0x{TT_RAM:X}                  | arcade mode only (the user, 2026-12-15): not in a time trial...
    bne.s 9f
    tst.b 0x{TWO_P:X}                   | ...nor 2P CHALLENGE (there Novice's slot machine pays nothing either)
    bne.s 2f
    cmpa.l #0x{nov:X},%a0
    bne.s 1f
    lea wm_areas(%pc),%a0               | Novice: with the windmill spots
    bra.s 9f
1:  cmpa.l #0x{exp:X},%a0
    bne.s 9f
    lea ex_areas(%pc),%a0               | Expert: with the zigzag's gates
9:  rts
2:  cmpa.l #0x{nov:X},%a0
    bne.s 9b
    lea n2p_areas(%pc),%a0              | 2P: Novice without the slot machine's check
    rts
    .even
wm_areas: .byte {", ".join(str(b) for b in wm_new)}
    .even
ex_areas: .byte {", ".join(str(b) for b in ex_new)}
    .even
n2p_areas: .byte {", ".join(str(b) for b in n2p)}
""", why="Novice's windmill spots, expert's zigzag gates, 2P's slot machine")
    rom.write(0x1C1A8, jsr(wm) + bytes.fromhex("4E71"), expect=bytes.fromhex("43ED2364206D0BB4"),
              why="the area list's copy: the secret 1UPs' spots")

    # --- The slot machine's reels settle on a whole symbol (the user's pick, 2026-12-15) ----------------------------
    # Novice's three reels (touch things of types 3 / 4, 0x19588: each scrolls 16 px a step, 48 steps a turn - six
    # symbols, kitten / BAR / bell / 7 / chicken / cherry, each with a PASS gap, 8 steps apiece; reel 2 runs the
    # other way) stop dead once the rod is 128 px past one, anywhere in a symbol. The slot window (0x20348) pays if
    # their steps are within 1 of each other - one chance in hundreds. Now (Plus, Novice) a reel stopping slides on or
    # back to its symbol's middle, a step a frame (4 at most), so three alike line up and pay. It stops at
    # REEL_STOP px past instead, so the last reel has settled before the rod can reach the window. Reel 2 is drawn a
    # step lower than the others, so it settles a step before them (level on screen; the check allows 1).
    REEL_STOP = 112                         # px past a reel's x the rod stops it (the game's: 128, 60 px past the
                                            # column's right edge; the column runs -12..68. 28, halfway across, was
                                            # tried 2026-12-15 and dropped: the slide jumped under the rod)
    REEL_AT = 4                             # the step within a symbol (0-7) a reel settles on
    REEL_SETTLE = True                      # True: a stopped reel slides to its symbol's middle (the user's pick).
                                            # False: it stops dead, as the game's (tried 2026-12-15: too hard)
    reel = rom.place_code(f"""
    tst.b 0x{PLUS_OFF:X}
    bne.w 0f
    cmpi.w #1,0x108086                  | Novice only
    bne.w 0f
    cmpi.w #{REEL_STOP},%d0
    blt.w 8f                            | not yet: it spins
{"" if REEL_SETTLE else "    moveq #-1,%d0                       | stops dead" + chr(10) + "    rts" + chr(10)}    movem.l %d1-%d3/%a1,-(%sp)
    move.w (%a0),%d0                    | the reel's object
    lsl.w #7,%d0
    lea 0x100000,%a1
    adda.w %d0,%a1
    move.w 8(%a1),%d1                   | its step
    andi.w #0x7FFF,%d1
    lsr.w #2,%d1
    move.w 32(%a0),%d2                  | part of a step: round to the nearest
    beq.s 2f
    clr.w 32(%a0)
    moveq #1,%d0                        | (type 3 scrolls down, 4 up)
    cmpi.w #3,2(%a0)
    beq.s 3f
    moveq #-1,%d0
3:  muls %d2,%d0
    sub.w %d0,8(%a0)
    cmpi.w #8,%d2
    bcs.s 2f
    addq.w #1,%d1
    cmpi.w #47,%d1
    bls.s 2f
    moveq #0,%d1
2:  moveq #{REEL_AT},%d3                | where it should stop (the check's terms: reel 2's step counts down)
    move.w %d1,%d2
    cmpi.w #3,2(%a0)
    beq.s 4f
    moveq #{(REEL_AT - 1) % 8},%d3
    moveq #46,%d2
    sub.w %d1,%d2
    bpl.s 4f
    moveq #47,%d2
4:  sub.w %d2,%d3
    andi.w #7,%d3                       | steps on to there
    beq.s 7f
    moveq #1,%d2
    cmpi.w #4,%d3
    bls.s 5f
    moveq #-1,%d2                       | or back, if nearer
5:  cmpi.w #3,2(%a0)
    beq.s 6f
    neg.w %d2
6:  add.w %d2,%d1
    bpl.s 61f
    moveq #47,%d1
61: cmpi.w #47,%d1
    bls.s 7f
    moveq #0,%d1
7:  move.w 8(%a1),%d0
    andi.w #0x8000,%d0
    lsl.w #2,%d1
    or.w %d1,%d0
    move.w %d0,8(%a1)
    movem.l (%sp)+,%d1-%d3/%a1
    moveq #-1,%d0                       | (minus: the spin skipped)
    rts
8:  moveq #0,%d0
    rts
0:  cmpi.w #128,%d0                     | (the instructions replaced)
    bge.s 9f
    moveq #0,%d0
    rts
9:  moveq #-1,%d0
    rts
""", why="Novice's slot machine: the reels settle on a symbol")
    rom.write(0x19590, jsr(reel) + bytes.fromhex("6B6E"), expect=bytes.fromhex("0C4000806C000070"),
              why="a reel's stop: settled on a symbol")
