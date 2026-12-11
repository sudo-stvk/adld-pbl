#!/usr/bin/env python3
"""
One-command build for SiliconShield-X.

  python build.py          assemble programs/*.asm and generate the Logisim circuits
  python build.py --test   ... and run the emulator-vs-Logisim co-simulation tests

Outputs (project root):
  SiliconShield-X.circ           CPU with 128x128 Pac-Man in the instruction ROM
  SiliconShield-X_bricks.circ    CPU with Brick Breaker in the instruction ROM
  SiliconShield-X_selftest.circ  CPU with the self-test program in the instruction ROM
"""
import glob, os, subprocess, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import assembler
from build_circuit import build
from circ import lint


def main():
    for src in sorted(glob.glob(os.path.join(ROOT, "programs", "*.asm"))):
        words, listing = assembler.assemble_file(src)
        base = os.path.splitext(src)[0]
        assembler.write_hex(words, base + ".hex")
        open(base + ".lst", "w").write(listing + "\n")
        print(f"assembled {os.path.basename(src)}: {len(words)} words")
    for prog, out, mode in (("pacman", "SiliconShield-X.circ", "pacman"),
                            ("bricks", "SiliconShield-X_bricks.circ", "bricks"),
                            ("selftest", "SiliconShield-X_selftest.circ", "pong")):
        words, _ = assembler.assemble_file(os.path.join(ROOT, "programs", prog + ".asm"))
        P = build(words, ui_mode=mode)
        probs = [m for m in lint(P)]
        for m in probs:
            print("  lint:", m)
        P.write(os.path.join(ROOT, out))
        print(f"generated {out}  ({prog}.asm in the instruction ROM)")
    if "--test" in sys.argv:
        sys.exit(subprocess.call([sys.executable, os.path.join(ROOT, "tests", "run_tests.py")]))


if __name__ == "__main__":
    main()
