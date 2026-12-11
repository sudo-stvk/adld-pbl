# SiliconShield-X

**A fault-tolerant 16-bit RISC processor with triple modular redundancy, error-correcting memory and interactive graphics. It is built and simulated entirely in Logisim Evolution (compatible with v3.7.2 through v5.0.0+).**

ADLD experiential learning, Domain 1 (digital system design with combinational and sequential circuits).

| file | what it is |
|---|---|
| `SiliconShield-X.circ` | the complete v2 computer (`128×128` seamless 4×4 display wall), with **4-Ghost Pac-Man** loaded |
| `SiliconShield-X_bricks.circ` | the same v2 computer, with **Brick Breaker** loaded (`programs/pong.hex` also preserved) |
| `SiliconShield-X_selftest.circ` | the same v2 computer, with the **self-test** program loaded |
| `programs/*.asm / .hex / .lst` | assembly source, ROM image (loadable in Logisim) and listing |
| `assembler.py` | two-pass assembler (labels, pseudo-instructions, `.equ`, char literals) |
| `cpu_emulator.py` | cycle-accurate Python reference model, with the same fault switches |
| `isa.py` | single source of truth: opcodes, control-ROM contents, SECDED code |
| `tests/run_tests.py`, `tests/results.md` | co-simulation: emulator vs the Logisim circuit, 10 fault scenarios |
| `analysis/reliability.py`, `docs/reliability.md` | reliability experiments (TMR theory vs trials, program survival, SECDED) |
| `docs/ISA.md` | instruction set, memory map, control word |
| `tools/` | circuit generator (`build_circuit.py`) and Logisim helper tools |
| `build.py` | rebuilds everything: `python build.py --test` |

## Architecture

```
 assembly --assembler.py--> INSTRUCTION_ROM (4K x 16)
                                  |
   PC_REG --> +1 / branch adder --+--> CONTROL (128 x 19 microcode ROM, address = opcode:funct)
                                  |
                       REGFILE (8 x 16, r0 = 0, 2 read / 1 write)
                                  |
          +-------------------- TMR_ALU ---------------------+
          |  ALU_A --XOR fault--+                            |
          |  ALU_B --XOR fault--+--> VOTER16 (AB+BC+CA) -----+--> result (or raw ALU_A if PROT_OFF)
          |  ALU_C -------------+    C / V flag voters       |    MISMATCH, BAD_A/B/C
          +--------------------------------------------------+
                                  |
                 address decode: FFxx = I/O, else RAM
                  /                                   \
   ECC_RAM: ECC_ENC -> RAM 1K x 22 -> fault XOR ->      MMIO: FF00 pixel -> RGB video 32x32
            ECC_DEC (correct 1 bit / detect 2 bits)           FF01 keyboard (read consumes)
                  \                                   /       FF02 score -> 4 hex digits
                   write-back mux (ALU / load / PC+1)         FF03 TTY (text output)
```

* **Single-cycle Harvard CPU:** 16-bit instructions and data, 8 registers, Z/N/C/V flags, 16 opcodes (see `docs/ISA.md`).
* **TMR:** three identical `ALU16` subcircuits compute every operation. A bitwise majority voter, `Y = AB + BC + CA`, masks any single faulty ALU. Carry and overflow are voted as well. Comparators flag *which* ALU disagrees, and a counter records every masked fault.
* **SECDED memory + `DED` auto-rollback:** 16 data bits + 5 Hamming bits + 1 overall parity bit = 22-bit words. A single-bit error is corrected and counted (`CNT_ECC`). On a double-bit error (`DED & ~PROT_OFF`), if software saved a checkpoint (`CHKPT_SAVE` at `0xFF0B`), the CPU executes an atomic 1-cycle hardware rollback restoring `R1..R7`, `FLAGS`, and `PC` from the shadow bank and increments `CNT_ROLLBACK`; without a checkpoint (`selftest.asm`), the bad value is blocked and the CPU halts safely (`ECC_FATAL` + `HALTED`).
* **Seamless `128×128` 4×4 display wall, LFSR & Timer IRQ:** 16 × `32×32` `RGB Video` tiles (`scale=5`, `dx=160`, `dy=170`) addressed via 7-bit `VID_X`/`VID_Y` + 4-to-16 tile decoder + 1-cycle `VID_RST` clear (with full `0xFF00` backward compatibility), a 16-bit Galois LFSR (`0xFF08`, taps `16,14,13,11`), and a programmable frame timer (`0xFF09`/`0xFF0A`, vector `0x0002`, `RETI` `0xD000`).
* **Fault injection and comparison:** `PROT_OFF` selects the raw ALU-A result and the uncorrected memory data. The same CPU, program and faults can then be compared with protection on and off.

## Running it in Logisim

1. Open `SiliconShield-X.circ` (128×128 4-Ghost Pac-Man), `SiliconShield-X_bricks.circ` (Brick Breaker), or `SiliconShield-X_selftest.circ` (self-test) in Logisim Evolution (3.7.2 through 5.0.0+; generated `.circ` files target the 3.7.2 schema so they open cleanly on both lab PCs and newer 5.0.0+ installs). `programs/pong.hex` can also be loaded via `INSTRUCTION_ROM → Load Image...`.
2. **Simulate → Tick Frequency → the highest value**, then **Simulate → Ticks Enabled** (Ctrl+K).
3. **Ctrl+R** (Simulate → Reset Simulation) restarts from the same initial state: PC = 0, RAM and display cleared.
4. Flip a switch by clicking it with the **Poke tool** (hand icon). For **Pac-Man** (`SiliconShield-X.circ`), click the **Keyboard** component and use `w`/`a`/`s`/`d` (buffered corner turning); the scoreboard shows decimal **SCORE/10** and **LIVES** (`03`–`00`), and toggling **`SEU_DED`** `0 → 1` injects a transient 2-bit RAM error that rolls back cleanly (`CNT_ROLLBACK` increments). For **Brick Breaker** (`SiliconShield-X_bricks.circ`), use `a`/`d`; for **Pong** (`programs/pong.hex`), use `w`/`s`.
5. To run a different program, right-click `INSTRUCTION_ROM` → **Load Image…** → choose a `programs/*.hex` file, then press Ctrl+R.

Speed: Logisim 3.7.2 simulates this circuit at about 100 clock cycles per second (Logisim 5.0.0 runs several times faster). The self-test (1,364 cycles) finishes in about 15 seconds on 3.7.2 (a few seconds on 5.0.0). Pong needs about 70 cycles per frame, so it runs smoothly enough to show paddle control, bouncing, scoring and the effect of faults. The `DELAY` constant in `pong.asm` is 0.

Layout: All fault-injection switches, clock, keyboard, status LEDs, counters, registers, 32×32 RGB display, score digits and TTY are grouped into a compact top-left **Demo Panel** (~1180 × 815 px) so the entire demo fits on one screen at 100 % zoom, with the CPU, ROM and MMIO glue placed below it.

## Demo script (about 10 minutes)

**A. The protected computer works (selftest).** Open `SiliconShield-X_selftest.circ`, enable ticks. The TTY prints one line per instruction test, then `PASS`, and the score display shows `600D`.

**B. TMR masks an ALU fault.** Ctrl+R, set **FAULT_A = 1**, run. You still get `PASS`, but the **MISMATCH** and **BAD_A** LEDs light and **CNT_TMR** counts every masked fault.
Set **FAULT_B = 1** as well: two of three ALUs are now wrong, TMR is defeated, and the program goes wrong. This is the stated limit of TMR.

**C. Without protection the same fault breaks the program.** Ctrl+R, **FAULT_A = 1, PROT_OFF = 1**: no output, the program runs wild, and **CNT_TMR** stays 0 because protection is bypassed. Single-event upset: with PROT_OFF = 0, toggle **SEU_A** 0 → 1 during a run; exactly one cycle is corrupted and masked.

**D. SECDED memory.** Ctrl+R, **MEM_FLIP1 = 1**: every word read from RAM has one flipped bit. You still get `PASS`, the **ECC_FIX** LED flashes and **CNT_ECC** reaches 102.
With **PROT_OFF = 1**, the hex digits print as garbage (`A7777. B6103 …`) and the run ends in `FAIL`.
With **MEM_FLIP2 = 1** (protection on), the first read gives a double error: **ECC_FATAL** and **HALTED** light up and the CPU stops before using the bad data.

**E. Pong.** Open `SiliconShield-X.circ`, enable ticks, click the keyboard and play with `w`/`s`. Turn **FAULT_A** on: the game keeps running normally while CNT_TMR climbs. Add **PROT_OFF**: the game is destroyed.

**F. Numbers.** Show `tests/results.md` (Logisim and emulator agree in every scenario) and `docs/reliability.md` (theory 3R²−2R³ vs simulated trials, program survival rates, SECDED table, 37.5 % storage overhead).

## Setup for teammates (only needed to rebuild or run the tests)

You only need Logisim Evolution (3.7.2 through 5.0.0+) to *open* the `.circ` files. The `.circ` files target the 3.7.2 XML schema so they work across both older lab installs and 5.0.0+.

To rebuild the `.circ` files (`python build.py`), you only need **Python 3.10+** (all component and subcircuit pin geometries are cached in `tools/probe_cache.json`; `pip install matplotlib` is only needed for the reliability chart).

To run the headless co-simulation tests (`python tests/run_tests.py`), you also need a Logisim Evolution CLI runtime (either option works):

* **Logisim Evolution 5.0.0+ native binary** (e.g. Windows `.msi` installer at `C:\Program Files\logisim-evolution\logisim-evolution.exe` — bundles its own OpenJDK 21 runtime, no separate JDK needed), **or**
* **A Logisim Evolution `.jar` + compatible JDK**: JDK **21+** for Logisim 5.0.0+, or JDK **16+** for Logisim 3.7.2–4.x (`java` and `javac` on PATH, or set `JAVA_HOME`; `javac` is only needed if probing new uncached components).

The scripts discover Logisim automatically in this priority order:
1. `LOGISIM_PATH` environment variable (`.exe`, native binary, or `.jar`; legacy `LOGISIM_JAR` and a git-ignored `logisim.local` file in the project root are also supported):
   * cmd: `set LOGISIM_PATH=C:\Program Files\logisim-evolution\logisim-evolution.exe`
   * PowerShell: `$env:LOGISIM_PATH="C:\Program Files\logisim-evolution\logisim-evolution.exe"`
2. Installed native `logisim-evolution.exe` / system `logisim-evolution` binary
3. Any `logisim-evolution*.jar` in `lib/`, `~/Downloads`, `~/Desktop`, your home folder, or Program Files, paired with a compatible Java runtime

Check your setup with `python tools/config.py`. It prints the Logisim CLI and Java runtime it found.

## Rebuilding / verifying

```
python build.py --test      # assemble, generate both .circ files, run all 10 co-simulation scenarios
python cpu_emulator.py programs/selftest.hex --fault-a --prot-off
python analysis/reliability.py
```

The `.circ` files are generated from `tools/build_circuit.py`. Each pin's position is read from Logisim itself (`tools/Probe.java`), so every connection is exact. The circuits are ordinary Logisim files: every subcircuit can be opened, inspected and edited in the GUI.

## Known limits (as stated in the proposal)

* Protection covers the ALU outputs (including flags) and the data RAM. The PC, register file, control ROM and voter are not replicated.
* SECDED guarantees correction of 1 bit and detection of 2 bits per word. Three or more flipped bits are not guaranteed to be handled.
* All timing numbers are simulation cycles. No physical timing or power claims are made.
