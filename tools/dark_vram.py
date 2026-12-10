#!/usr/bin/env python3
"""Find VRAM writes made on the picture's lines while the screen is black: replay the recorded tests and list them.

    python3 tools/dark_vram.py                 build, then replay every test in tests/clips.txt
    python3 tools/dark_vram.py twop            just those tests
    python3 tools/dark_vram.py --no-build      use the build that's there

Over a black screen (a screen change, a fade), sprite / fix-layer VRAM written while the picture's lines are drawn
can show on real hardware as dots or static on those lines - near the top when the work spills just past the
vblank (blues-journey-plus 2026-12-04; the user's Pocket, tim-plus 2026-12-09). MAME shows nothing. Each writer is
listed by PC with how many writes, on how many dark frames, the TV lines (16 = the picture's top) and the frame of
its first one.
"""
import argparse
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import palette_timing as pt  # noqa: E402

OUT = pt.ROOT / "build" / "dark_vram"


def play(name, save):
    out = OUT / (name + ".txt")
    out.unlink(missing_ok=True)
    env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", DARK_VRAM_OUT=str(out))
    subprocess.run(["mame", "aes", "-hash", "build/aes", "-rompath", "build/aes", "-cart", "irrmaze", "-state", save,
                    "-window", "-video", "none", "-sound", "none", "-nothrottle", "-skip_gameinfo", "-noautosave",
                    "-cfg_directory", str(OUT / "cfg"), "-nvram_directory", str(OUT / "nvram"),
                    "-input_directory", "tests/clips", "-playback", name + ".inp", "-exit_after_playback",
                    "-autoboot_script", "tools/dark_vram.lua"], cwd=pt.ROOT, env=env, capture_output=True)
    return name, out.read_text().splitlines() if out.exists() else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("names", nargs="*", help="tests' names (default: all of them)")
    ap.add_argument("--no-build", action="store_true", help="don't rebuild first")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 4) // 2))
    args = ap.parse_args()
    tests = {}
    for line in (pt.ROOT / "tests" / "clips.txt").read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            name, save = line.split()[:2]
            if (pt.ROOT / "tests" / "clips" / (name + ".inp")).exists():
                tests[name] = save
    names = args.names or sorted(tests)
    OUT.mkdir(parents=True, exist_ok=True)
    pt.OUT.mkdir(parents=True, exist_ok=True)
    if not args.no_build or not (pt.OUT / "build.log").exists():
        pt.build()
    blocks = pt.code_blocks()
    found, failed = {}, []
    with ThreadPoolExecutor(args.jobs) as pool:
        for name, lines in pool.map(lambda n: play(n, tests[n]), names):
            if lines is None:
                failed.append(name)
                continue
            for line in lines:
                pc, n, frames, first, last, at = line.split()
                f = found.setdefault(int(pc, 16), [0, 0, 999, -1, {}])
                f[0] += int(n); f[1] += int(frames)
                f[2], f[3] = min(f[2], int(first)), max(f[3], int(last))
                f[4][name] = int(at)
    for pc in sorted(found, key=lambda p: -found[p][1]):
        n, frames, first, last, where = found[pc]
        what = "the game" if pc < pt.ORIGINAL_END else "the BIOS" if pc >= 0xC00000 else next(
            (why for at, size, why in blocks if at <= pc < at + size), "?")
        print("%06X  %6d writes on %4d dark frames, lines %3d-%3d  %s" % (pc, n, frames, first, last, what))
        print("        in: " + ", ".join("%s (frame %d)" % kv for kv in sorted(where.items())))
    print("%d tests, %d writers over black%s" % (len(names) - len(failed), len(found),
                                                 "; no log from: " + ", ".join(failed) if failed else ""))


if __name__ == "__main__":
    main()
