# SiliconShield-X reliability analysis

All numbers come from simulated trials in `cpu_emulator.py`. It models the circuit bit for bit, and the test bench `tests/run_tests.py` checks it against the Logisim circuit. These are logical fault models only. No physical timing or power claims are made.

## 1. TMR per-operation reliability

Each of the three ALUs fails independently with probability `1-R` per operation. A failed ALU outputs its result XOR a corruption pattern. Two corruption models are used:

* **identical pattern**: every failing ALU produces the same wrong value. This is the worst case for a voter and is exactly the assumption behind `3R^2 - 2R^3`.
* **random pattern**: each failing ALU gets an independent random non-zero 16-bit pattern. Bitwise voting can then still recover bits where the two wrong ALUs disagree, so TMR does *better* than the formula.

20000 random operations per point:

| ALU reliability R | simplex (simulated) | TMR theory 3R²-2R³ | TMR simulated, identical pattern | TMR simulated, random pattern |
|---|---|---|---|---|
| 0.50 | 0.4985 | 0.5000 | 0.5034 | 0.5072 |
| 0.60 | 0.6061 | 0.6480 | 0.6485 | 0.6519 |
| 0.70 | 0.7029 | 0.7840 | 0.7843 | 0.7862 |
| 0.80 | 0.8032 | 0.8960 | 0.8960 | 0.8972 |
| 0.90 | 0.8972 | 0.9720 | 0.9728 | 0.9731 |
| 0.95 | 0.9516 | 0.9928 | 0.9920 | 0.9921 |
| 0.99 | 0.9893 | 0.9997 | 0.9998 | 0.9998 |

TMR beats a single ALU only while R > 0.5; at R = 0.5 both give 0.5. The identical-pattern simulation matches the formula to within sampling error.

![TMR reliability](tmr_reliability.png)

## 2. Whole-program success under random ALU upsets

`selftest.asm` (about 1300 cycles) was run 200 times per point. In every cycle, each ALU independently gets a random single-bit upset with probability p. A trial succeeds when the program prints PASS. Any wrong result, hang or crash counts as a failure.

| upset probability p per ALU per cycle | success, protection OFF | success, TMR ON | faults masked per run (avg) |
|---|---|---|---|
| 0.0005 | 88.0% | 100.0% | 1.9 |
| 0.001 | 75.0% | 100.0% | 3.9 |
| 0.005 | 28.5% | 99.5% | 18.9 |
| 0.01 | 7.0% | 99.0% | 39.2 |
| 0.02 | 0.0% | 97.5% | 78.6 |
| 0.05 | 0.5% | 83.5% | 220.4 |

Without protection, one upset in roughly 1300 cycles is usually enough to break the run. With TMR the program survives until two ALUs are wrong on the *same bit* in the *same cycle*.

## 3. SECDED (22,16) memory

20000 random 16-bit words per row are encoded, k random distinct codeword bits are flipped, and the word is decoded.

| flipped bits k | returned correct data | flagged corrected (SEC) | flagged uncorrectable (DED) | silent wrong data |
|---|---|---|---|---|
| 0 | 100.0% | 0.0% | 0.0% | 0.0% |
| 1 | 100.0% | 100.0% | 0.0% | 0.0% |
| 2 | 6.2% | 0.0% | 100.0% | 0.0% |
| 3 | 0.3% | 100.0% | 0.0% | 99.7% |
| 4 | 0.2% | 0.0% | 96.5% | 3.5% |

All single-bit errors are corrected and all double-bit errors are detected. With 3 or more errors the result is not guaranteed, as the proposal states. Storage overhead is 6/16 = **37.5 %**, and TMR costs 3 ALUs plus a voter.

## 4. Cost summary

* selftest.asm: 1301 cycles (single-cycle CPU, so 1 instruction per cycle)
* TMR: 3 x ALU16 + an 18-bit majority voter + 3 comparators. No extra cycles, because voting is combinational.
* SECDED: 22-bit RAM words (+37.5 %), an encoder (6 XOR trees) and a decoder (6 XOR trees, a 5-to-32 decoder, a 22-bit XOR). No extra cycles.
* Double-error halt latency: **0 cycles**. The bad load never reaches the register file, and the CPU is halted at the end of that same cycle.
