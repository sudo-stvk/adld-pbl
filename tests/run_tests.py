#!/usr/bin/env python3
"""
Co-simulation test bench: every scenario is run on
  (1) the Python reference emulator and
  (2) the generated Logisim circuit (headless, logisim-evolution -t)
and the TTY text + final counters (including CNT_ROLLBACK) must match exactly.
Results go to tests/results.md.

usage: python tests/run_tests.py [program.asm] [--only NAME]
"""
import os, subprocess, sys, time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import assembler, cpu_emulator
from build_circuit import build
from circ import lint
import config

BUILD = os.path.join(ROOT, "build", "tests")
os.makedirs(BUILD, exist_ok=True)

SCENARIOS = [
    # name, switches, expectation (text for the report)
    ("baseline", {}, "all tests PASS"),
    ("alu_fault_protected", {"FAULT_A": 1}, "PASS, every cycle masked by voter"),
    ("alu_fault_custom_mask", {"FAULT_A": 1, "FAULT_MASK": 0x8001}, "PASS with a different corruption pattern"),
    ("alu_fault_B_protected", {"FAULT_B": 1}, "PASS, fault in ALU-B masked"),
    ("two_alu_faults", {"FAULT_A": 1, "FAULT_B": 1}, "TMR defeated (2 of 3 wrong) - program corrupted"),
    ("alu_fault_unprotected", {"FAULT_A": 1, "PROT_OFF": 1}, "no protection - program corrupted / hangs"),
    ("mem_1bit_protected", {"MEM_FLIP1": 1}, "PASS, every RAM read corrected by SECDED"),
    ("mem_1bit_unprotected", {"MEM_FLIP1": 1, "PROT_OFF": 1}, "wrong data reaches the program"),
    ("mem_2bit_protected", {"MEM_FLIP2": 1}, "double error detected -> safe halt (no checkpoint)"),
    ("mem_2bit_unprotected", {"MEM_FLIP2": 1, "PROT_OFF": 1}, "wrong data reaches the program"),
]

# Focused v2 hardware verification assembly programs
IRQ_LFSR_ASM = """
.org 0x0000
        J    go
        NOP
        J    isr
go:     LI   r6, 0xFF00
        LW   r1, 8(r6)          ; LFSR read 1 (non-zero)
        LW   r2, 8(r6)          ; LFSR read 2 (advancing)
        CMP  r1, r0
        BEQ  bad
        CMP  r1, r2
        BEQ  bad
        CLR  r5
        ADDI r1, r0, 20
        SW   r1, 9(r6)          ; TIMER_PERIOD = 20
        ADDI r1, r0, 1
        SW   r1, 10(r6)         ; TIMER_IE = 1
spin:   CMPI r5, 3
        BLT  spin
        SW   r0, 10(r6)         ; disable timer IE
        LI   r1, 'P'
        SW   r1, 3(r6)
        LI   r1, 'A'
        SW   r1, 3(r6)
        LI   r1, 'S'
        SW   r1, 3(r6)
        SW   r1, 3(r6)
        LI   r1, 0x600D
        HALT
bad:    LI   r1, 'F'
        SW   r1, 3(r6)
        HALT
isr:    INC  r5
        ADDI r1, r0, 3          ; ack IRQ_PENDING + keep TIMER_IE
        SW   r1, 10(r6)
        RETI
"""

DED_ROLLBACK_ASM = """
.org 0x0000
        LI   r6, 0xFF00
        LI   r3, 0x5A5A
        SW   r3, 0(r0)
        SW   r0, 11(r6)         ; CHKPT_SAVE (snapshots R1..R7, FLAGS, PC+1)
        LW   r4, 0(r0)          ; first pass hits SEU_DED -> atomic rollback; retry succeeds!
        CMP  r4, r3
        BNE  bad
        LI   r1, 'P'
        SW   r1, 3(r6)
        LI   r1, 'A'
        SW   r1, 3(r6)
        LI   r1, 'S'
        SW   r1, 3(r6)
        SW   r1, 3(r6)
        LI   r1, 0x600D
        HALT
bad:    LI   r1, 'F'
        SW   r1, 3(r6)
        HALT
"""

MAXCYC = 4000


def run_logisim(circ, fmt):
    cmd = config.find_logisim_cmd() + ["-t", fmt, circ]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    return r.stdout


def run_scenario(words, name, sw, maxcyc=MAXCYC):
    # --- emulator
    cpu = cpu_emulator.CPU(words, prot_off=bool(sw.get("PROT_OFF")), fault_a=bool(sw.get("FAULT_A")),
                           fault_b=bool(sw.get("FAULT_B")), mask=sw.get("FAULT_MASK", 0),
                           flip1=bool(sw.get("MEM_FLIP1")), flip2=bool(sw.get("MEM_FLIP2")),
                           seu_ded=bool(sw.get("SEU_DED")))
    cpu.run(maxcyc)
    emu = dict(tty=cpu.tty.rstrip(chr(10)), cyc=cpu.cycles, tmr=cpu.cnt_tmr, ecc=cpu.cnt_ecc,
               rb=cpu.cnt_rollback, halted=int(cpu.halted), fatal=int(cpu.ecc_fatal), r1=cpu.r[1])
    # --- logisim
    ov = {k: v for k, v in sw.items()}
    ov["MAXCYC"] = maxcyc
    P = build(words, ov)
    assert not [m for m in lint(P) if "only one" in m and not m.split("'")[1].startswith("f")], lint(P)
    path = os.path.join(BUILD, name + ".circ")
    P.write(path)
    tty = run_logisim(path, "tty")
    table = run_logisim(path, "table").strip().splitlines()
    cols = table[-1].split("\t")
    val = lambda s: int(s.replace(" ", ""), 2)
    hw = dict(tty=tty.rstrip(chr(10)), cyc=val(cols[0]), tmr=val(cols[1]), ecc=val(cols[2]),
              halted=val(cols[3]), fatal=val(cols[4]), r1=val(cols[5]), rb=val(cols[6]))
    return emu, hw


def main():
    asm_path = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else os.path.join(ROOT, "programs", "selftest.asm")
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    selftest_words, _ = assembler.assemble_file(asm_path)
    irq_words, _ = assembler.Assembler().assemble(IRQ_LFSR_ASM)
    rb_words, _ = assembler.Assembler().assemble(DED_ROLLBACK_ASM)
    pac_words, _ = assembler.assemble_file(os.path.join(ROOT, "programs", "pacman.asm"))

    all_jobs = [(name, selftest_words, sw, expect, MAXCYC) for name, sw, expect in SCENARIOS]
    all_jobs += [
        ("v2_irq_reti_lfsr", irq_words, {}, "LFSR + 3x Timer IRQ/RETI -> PASS", 500),
        ("v2_ded_rollback", rb_words, {"SEU_DED": 1}, "CHKPT_SAVE + SEU_DED -> 1 rollback, retry PASS", 500),
        ("pacman_fault_resilience", pac_words, {"FAULT_A": 1, "MEM_FLIP1": 1},
         "128x128 Pac-Man runs under TMR + SECDED faults (4000 cyc parity)", 4000),
    ]

    rows, ok_all = [], True
    for name, words, sw, expect, lim in all_jobs:
        if only and name != only:
            continue
        t0 = time.time()
        emu, hw = run_scenario(words, name, sw, maxcyc=lim)
        same = emu == hw
        ok_all &= same
        verdict = "PASS" if "PASS" in hw["tty"] else (
            "RUNNING (PACMAN)" if "PACMAN" in hw["tty"] and not hw["fatal"] else (
                "HALT(ECC)" if hw["fatal"] else (
                    "FAIL" if "FAIL" in hw["tty"] else "no result (hung)")))
        print(f"{'OK ' if same else 'MISMATCH'} {name:24s} program:{verdict:18s} cycles={hw['cyc']:5d} "
              f"tmr={hw['tmr']:5d} ecc={hw['ecc']:4d} rb={hw['rb']:3d} halted={hw['halted']} fatal={hw['fatal']}"
              f"  ({time.time() - t0:.0f}s)")
        if not same:
            print("   emulator:", emu)
            print("   logisim :", hw)
        tty1 = hw["tty"].strip().replace("\n", " / ")
        sw_txt = ", ".join(f"{k}={v:#x}" if k == "FAULT_MASK" else k for k, v in sw.items()) or "-"
        rows.append(f"| {name} | {sw_txt} | {expect} | {verdict} | {hw['cyc']} | {hw['tmr']} | {hw['ecc']} | "
                    f"{hw['rb']} | {hw['halted']} | {hw['fatal']} | {'yes' if same else 'NO'} |\n"
                    f"|  |  | TTY: `{tty1[:180]}` | | | | | | | | |")
    if not only:
        with open(os.path.join(ROOT, "tests", "results.md"), "w", encoding="utf-8") as f:
            f.write(f"# Co-simulation results: {os.path.basename(asm_path)} + v2 Hardware & Pac-Man\n\n")
            f.write("Each scenario ran on the Logisim circuit (headless) and on the Python emulator.\n\n")
            f.write("| scenario | switches | expected | program result | cycles | TMR masked | ECC corrected | "
                    "DED rollbacks | halted | ECC fatal | emulator == Logisim |\n"
                    "|---|---|---|---|---|---|---|---|---|---|---|\n")
            f.write("\n".join(rows) + "\n")
    print("\nALL SCENARIOS MATCH" if ok_all else "\nSOME SCENARIOS DIFFER")
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
