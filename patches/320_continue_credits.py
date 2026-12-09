NAME = "continue-credits"
DESCRIPTION = ("Home console / standard MVS: CONTINUE? on the continue screen, and the staff roll's job titles as "
               "nouns (PRODUCER, DIRECTOR, DESIGNER, PROGRAMMER)")

# CONTINUE (the continue screen) is a fix-layer line in the big heading font: script 0x31B4E (row 11, from column
# 12, 16 tiles a row), blinked by script 0x31B26 (the same place, blank). Both come from the script table 0x2D708
# and are queued by 0x1F14 (patches 020 / 120 already hook it). Here, with the Plus on, the queue swaps in copies
# one column further left and two tiles wider: the font's own "?" (tiles 0x428 / 0x429 over 0x438 / 0x439) after
# the word, so it stays centred.
#
# The staff roll's headings PRODUCE / DIRECT / DESIGN / PROGRAM (scripts 1, 3, 5 and 12 of the roll's table 0x17308)
# become PRODUCER / DIRECTOR / DESIGNER / PROGRAMMER: new scripts in patch 220's style (centred), put into patch
# 220's console copy of the script table (found by its contents) - the cabinet keeps the original table.

from patchlib import load_patch, jsr, find_once

PLUS_OFF = 0x10EC63                     # patch 280's switch: 0 = the Plus on
QUEUE = 0x1F14
SHOW, BLINK = 0x31B4E, 0x31B26          # CONTINUE, and its blank for the blink
WORD = "CONTINUE?"
QUESTION = ([0x28, 0x29], [0x38, 0x39])  # the heading font's "?": tiles 0x428 / 0x429 over 0x438 / 0x439
COL, ROW = 11, 11                       # the new line's first column (was 12) and row
HEADINGS = {1: "PRODUCER", 3: "DIRECTOR", 5: "DESIGNER", 0xC: "PROGRAMMER"}   # roll script number: new heading
ROLL_SCRIPTS, N_ROLL_SCRIPTS = 0x17308, 0x2F


def heading_line(word, tiles):
    """A fix script for one line of the heading font at COL / ROW (two rows of tiles; tiles=False: blanks)."""
    m220 = load_patch("220_credits_plus.py")
    top, bottom = m220.heading_tiles(word.rstrip("?"))  # (the helper knows only letters and digits)
    if word.endswith("?"):
        top, bottom = top + QUESTION[0], bottom + QUESTION[1]
    n = len(top)
    if not tiles:
        top = bottom = [0xFF] * n
    out = (0x7000 + 32 * COL + ROW).to_bytes(2, "big")
    out += bytes([0x40 | (n - 1), 0xF4 if tiles else 0x00]) + bytes(top)
    out += bytes([0x80 | (n - 1), 0x01]) + bytes(bottom) + b"\x00"
    return out


def apply(rom):
    m220 = load_patch("220_credits_plus.py")
    top, bottom = m220.heading_tiles("CONTINUE")
    want = bytes([0x71, 0x8B, 0x4F, 0xF4]) + bytes(top) + bytes([0x8F, 0x01]) + bytes(bottom) + b"\x00"
    assert rom.data[SHOW:SHOW + len(want)] == want, "continue: CONTINUE's script isn't as expected"
    assert rom.data[QUEUE:QUEUE + 2] == bytes.fromhex("4EB9"), "the fix-script queue isn't hooked as expected"
    queue_hook = rom.u32(QUEUE + 2)

    # patch 220's console script table: the original pointers, then its two
    originals = b"".join(rom.data[ROLL_SCRIPTS + 4 * i:ROLL_SCRIPTS + 4 * i + 4] for i in range(N_ROLL_SCRIPTS))
    table = find_once(rom, originals, "patch 220's copy of the staff roll's script table")

    data = lambda b: ", ".join("0x%02X" % c for c in b)
    heads = "\n    .even\n".join("head_%d: .byte %s" % (i, data(m220.script(*m220.heading_tiles(w), 0x14)))
                      for i, w in HEADINGS.items())
    code = f"""
    bra.w queue                         | +0: the fix-script queue
    .long {", ".join("head_%d" % i for i in HEADINGS)}   | +4: the new headings' addresses
queue:
    tst.b 0x{PLUS_OFF:X}
    bne.s 9f
    cmpa.l #0x{SHOW:X},%a6
    bne.s 1f
    lea show(%pc),%a6
    bra.s 9f
1:  cmpa.l #0x{BLINK:X},%a6
    bne.s 9f
    lea blink(%pc),%a6
9:  jmp 0x{queue_hook:X}                | the earlier patches' hook (it does the instruction 0x1F14 held)

| (each script starts on an even address: the runner reads its first word - an odd one is an address error)
    .even
show: .byte {data(heading_line(WORD, True))}
    .even
blink: .byte {data(heading_line(WORD, False))}
    .even
{heads}
    .even
"""
    base = rom.place_code(code, why="CONTINUE? and the staff roll's job titles")
    rom.write(QUEUE, jsr(base), expect=jsr(queue_hook), why="fix-script queue: CONTINUE? on the console")
    for k, (i, w) in enumerate(HEADINGS.items()):
        rom.write(table + 4 * i, rom.data[base + 4 + 4 * k:base + 8 + 4 * k],
                  expect=rom.data[ROLL_SCRIPTS + 4 * i:ROLL_SCRIPTS + 4 * i + 4], why="staff roll: %s" % w)
