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
