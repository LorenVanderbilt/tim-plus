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
    rom.write(0xF1A5A, jsr(bd + 4), expect=bytes.fromhex("33D100401FFE"), why="the backdrop put back: black after the options")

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
