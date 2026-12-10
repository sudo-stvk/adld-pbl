#!/usr/bin/env python3
"""
Reliability analysis for SiliconShield-X (simulated trials vs theory).
Writes docs/reliability.md and docs/tmr_reliability.png.

  1. TMR per-operation reliability: simulated vs 3R^2 - 2R^3
  2. Whole-program success (selftest.asm) under random ALU faults, protected vs unprotected
  3. SECDED behaviour for 0..4 flipped bits per stored word
"""
import os, random, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
import isa, assembler
from cpu_emulator import CPU, alu

random.seed(2026)
DOCS = os.path.join(ROOT, "docs")
os.makedirs(DOCS, exist_ok=True)
out = []


def p(line=""):
    print(line)
    out.append(line)


# ------------------------------------------------------------------------------------------------
p("# SiliconShield-X reliability analysis")
p()
p("All numbers come from simulated trials in `cpu_emulator.py`. It models the circuit bit for bit, "
  "and the test bench `tests/run_tests.py` checks it against the Logisim circuit. These are logical "
  "fault models only. No physical timing or power claims are made.")
p()
p("## 1. TMR per-operation reliability")
p()
p("Each of the three ALUs fails independently with probability `1-R` per operation. A failed ALU "
  "outputs its result XOR a corruption pattern. Two corruption models are used:")
p()
p("* **identical pattern**: every failing ALU produces the same wrong value. This is the worst case "
  "for a voter and is exactly the assumption behind `3R^2 - 2R^3`.")
p("* **random pattern**: each failing ALU gets an independent random non-zero 16-bit pattern. Bitwise voting "
  "can then still recover bits where the two wrong ALUs disagree, so TMR does *better* than the formula.")
p()
N = 20000
Rs = [0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99]
rows = []
for R in Rs:
    ok_s = ok_same = ok_rand = 0
    for _ in range(N):
        a, b, op = random.getrandbits(16), random.getrandbits(16), random.randrange(8)
        good = alu(a, b, op)[0]
        fails = [random.random() > R for _ in range(3)]
        same_pat = random.randrange(1, 1 << 16)
        outs_same = [good ^ same_pat if f else good for f in fails]
        outs_rand = [good ^ random.randrange(1, 1 << 16) if f else good for f in fails]
        vote = lambda x, y, z: (x & y) | (y & z) | (z & x)
        ok_s += outs_same[0] == good
        ok_same += vote(*outs_same) == good
        ok_rand += vote(*outs_rand) == good
    rows.append((R, ok_s / N, 3 * R ** 2 - 2 * R ** 3, ok_same / N, ok_rand / N))
p(f"{N} random operations per point:")
p()
p("| ALU reliability R | simplex (simulated) | TMR theory 3R²-2R³ | TMR simulated, identical pattern | "
  "TMR simulated, random pattern |")
p("|---|---|---|---|---|")
for R, s, th, same, rnd in rows:
    p(f"| {R:.2f} | {s:.4f} | {th:.4f} | {same:.4f} | {rnd:.4f} |")
p()
p("TMR beats a single ALU only while R > 0.5; at R = 0.5 both give 0.5. The identical-pattern "
  "simulation matches the formula to within sampling error.")
p()

# chart
try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    BLUE, ORANGE, INK, INK2 = "#257de0", "#f47230", "#191919", "#666666"
    fig, ax = plt.subplots(figsize=(7, 4.4), dpi=150)
    xs = [i / 100 for i in range(50, 101)]
    ax.plot(xs, xs, color=BLUE, lw=2, label="Single ALU, theory R")
    ax.plot(xs, [3 * x * x - 2 * x ** 3 for x in xs], color=ORANGE, lw=2, label="TMR, theory 3R²−2R³")
    ax.scatter([r[0] for r in rows], [r[1] for r in rows], s=46, color=BLUE, edgecolor="white", lw=2, zorder=3,
               label="Single ALU, simulated")
    ax.scatter([r[0] for r in rows], [r[3] for r in rows], s=46, color=ORANGE, edgecolor="white", lw=2, zorder=3,
               marker="D", label="TMR, simulated")
    ax.set_xlabel("Reliability of one ALU per operation (R)", color=INK2)
    ax.set_ylabel("Probability the output is correct", color=INK2)
    ax.set_title("TMR reliability: theory vs simulated trials", color=INK, loc="left", fontsize=12)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#cccccc")
    ax.tick_params(colors=INK2)
    ax.grid(color="#eeeeee", lw=0.8)
    ax.set_axisbelow(True)
    ax.legend(frameon=False, labelcolor=INK, fontsize=9, loc="lower right")
    fig.tight_layout()
    fig.savefig(os.path.join(DOCS, "tmr_reliability.png"))
    p("![TMR reliability](tmr_reliability.png)")
    p()
except ImportError:
    pass

# ------------------------------------------------------------------------------------------------
p("## 2. Whole-program success under random ALU upsets")
p()
words, _ = assembler.assemble_file(os.path.join(ROOT, "programs", "selftest.asm"))
TRIALS = 200
p(f"`selftest.asm` (about 1300 cycles) was run {TRIALS} times per point. In every cycle, each ALU independently "
  "gets a random single-bit upset with probability p. A trial succeeds when the program prints PASS. "
  "Any wrong result, hang or crash counts as a failure.")
p()
p("| upset probability p per ALU per cycle | success, protection OFF | success, TMR ON | faults masked per run (avg) |")
p("|---|---|---|---|")
for pr in (0.0005, 0.001, 0.005, 0.01, 0.02, 0.05):
    res = {}
    masked = 0
    for prot in (False, True):
        okc = 0
        for t in range(TRIALS):
            cpu = CPU(words, prot_off=not prot)
            rnd = random.Random(t * 7919 + int(pr * 1e6))
            cpu.alu_fault_hook = lambda cyc, r=rnd, q=pr: tuple(
                (1 << r.randrange(16)) if r.random() < q else 0 for _ in range(3))
            cpu.run(5000)
            okc += cpu.halted and "PASS" in cpu.tty
            if prot:
                masked += cpu.cnt_tmr
        res[prot] = okc / TRIALS
    p(f"| {pr} | {res[False]:.1%} | {res[True]:.1%} | {masked / TRIALS:.1f} |")
p()
p("Without protection, one upset in roughly 1300 cycles is usually enough to break the run. With TMR the "
  "program survives until two ALUs are wrong on the *same bit* in the *same cycle*.")
p()

# ------------------------------------------------------------------------------------------------
p("## 3. SECDED (22,16) memory")
p()
N = 20000
p(f"{N} random 16-bit words per row are encoded, k random distinct codeword bits are flipped, and the word is decoded.")
p()
p("| flipped bits k | returned correct data | flagged corrected (SEC) | flagged uncorrectable (DED) | "
  "silent wrong data |")
p("|---|---|---|---|---|")
for k in range(5):
    good = secn = dedn = silent = 0
    for _ in range(N):
        d = random.getrandbits(16)
        cw = isa.ecc_encode(d)
        for b in random.sample(range(22), k):
            cw ^= 1 << b
        data, raw, sec, ded = isa.ecc_decode(cw)
        good += data == d
        secn += sec
        dedn += ded
        silent += (data != d) and not ded
    p(f"| {k} | {good / N:.1%} | {secn / N:.1%} | {dedn / N:.1%} | {silent / N:.1%} |")
p()
p("All single-bit errors are corrected and all double-bit errors are detected. With 3 or more errors the result is "
  "not guaranteed, as the proposal states. Storage overhead is 6/16 = **37.5 %**, and TMR costs 3 ALUs plus a voter.")
p()

# ------------------------------------------------------------------------------------------------
p("## 4. Cost summary")
p()
cpu = CPU(words)
cpu.run()
p(f"* selftest.asm: {cpu.cycles} cycles (single-cycle CPU, so 1 instruction per cycle)")
p("* TMR: 3 x ALU16 + an 18-bit majority voter + 3 comparators. No extra cycles, because voting is combinational.")
p("* SECDED: 22-bit RAM words (+37.5 %), an encoder (6 XOR trees) and a decoder (6 XOR trees, a 5-to-32 decoder, a 22-bit XOR). "
  "No extra cycles.")
p("* Double-error halt latency: **0 cycles**. The bad load never reaches the register file, and the CPU is "
  "halted at the end of that same cycle.")

open(os.path.join(DOCS, "reliability.md"), "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\nwrote docs/reliability.md")
