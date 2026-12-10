#!/usr/bin/env python3
"""
Co-simulation test bench: every scenario is run on
  (1) the Python reference emulator and
  (2) the generated Logisim circuit (headless, logisim-evolution -tty)
and the TTY text + final counters must match exactly.  Results go to tests/results.md.

usage: python tests/run_tests.py [program.asm] [--only NAME]
"""
import os, subprocess, sys, time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import assembler, cpu_emulator
from build_circuit import build
from circ import lint

import config  # tools/config.py: finds the Logisim jar (LOGISIM_JAR / logisim.local / auto-search)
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
    ("mem_2bit_protected", {"MEM_FLIP2": 1}, "double error detected -> safe halt, no bad write-back"),
    ("mem_2bit_unprotected", {"MEM_FLIP2": 1, "PROT_OFF": 1}, "wrong data reaches the program"),
]
MAXCYC = 4000


def run_logisim(circ, fmt):
    cmd = config.find_logisim_cmd() + ["-t", fmt, circ]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    return r.stdout


def run_scenario(words, name, sw):
    # --- emulator
    cpu = cpu_emulator.CPU(words, prot_off=bool(sw.get("PROT_OFF")), fault_a=bool(sw.get("FAULT_A")),
                           fault_b=bool(sw.get("FAULT_B")), mask=sw.get("FAULT_MASK", 0),
                           flip1=bool(sw.get("MEM_FLIP1")), flip2=bool(sw.get("MEM_FLIP2")))
    cpu.run(MAXCYC)
    emu = dict(tty=cpu.tty.rstrip(chr(10)), cyc=cpu.cycles, tmr=cpu.cnt_tmr, ecc=cpu.cnt_ecc, halted=int(cpu.halted),
               fatal=int(cpu.ecc_fatal), r1=cpu.r[1])
    # --- logisim
    ov = {k: v for k, v in sw.items()}
    ov["MAXCYC"] = MAXCYC
    P = build(words, ov)
    assert not [m for m in lint(P) if "only one" in m and not m.split("'")[1].startswith("f")], lint(P)
    path = os.path.join(BUILD, name + ".circ")
    P.write(path)
    tty = run_logisim(path, "tty")
    table = run_logisim(path, "table").strip().splitlines()
    cols = table[-1].split("\t")
    val = lambda s: int(s.replace(" ", ""), 2)
    hw = dict(tty=tty.rstrip(chr(10)), cyc=val(cols[0]), tmr=val(cols[1]), ecc=val(cols[2]), halted=val(cols[3]),
              fatal=val(cols[4]), r1=val(cols[5]))
    return emu, hw


def main():
    asm = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else os.path.join(ROOT, "programs",
                                                                                                    "selftest.asm")
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    words, _ = assembler.assemble_file(asm)
    rows, ok_all = [], True
    for name, sw, expect in SCENARIOS:
        if only and name != only:
            continue
        t0 = time.time()
        emu, hw = run_scenario(words, name, sw)
        same = emu == hw
        ok_all &= same
        verdict = "PASS" if "PASS" in hw["tty"] else ("HALT(ECC)" if hw["fatal"] else (
            "FAIL" if "FAIL" in hw["tty"] else "no result (hung)"))
        print(f"{'OK ' if same else 'MISMATCH'} {name:24s} program:{verdict:18s} cycles={hw['cyc']:5d} "
              f"tmr_masked={hw['tmr']:5d} ecc_fixed={hw['ecc']:4d} halted={hw['halted']} ecc_fatal={hw['fatal']}"
              f"  ({time.time() - t0:.0f}s)")
        if not same:
            print("   emulator:", emu)
            print("   logisim :", hw)
        tty1 = hw["tty"].strip().replace("\n", " / ")
        rows.append(f"| {name} | {', '.join(f'{k}={v:#x}' if k == 'FAULT_MASK' else k for k, v in sw.items()) or '-'} "
                    f"| {expect} | {verdict} | {hw['cyc']} | {hw['tmr']} | {hw['ecc']} | {hw['halted']} | "
                    f"{hw['fatal']} | {'yes' if same else 'NO'} |\n|  |  | TTY: `{tty1[:180]}` | | | | | | | |")
    if not only:
        with open(os.path.join(ROOT, "tests", "results.md"), "w", encoding="utf-8") as f:
            f.write(f"# Co-simulation results: {os.path.basename(asm)}\n\n")
            f.write(f"Each scenario ran on the Logisim circuit (headless) and on the Python emulator "
                    f"(limit {MAXCYC} cycles).\n\n")
            f.write("| scenario | switches | expected | program result | cycles | TMR masked | ECC corrected | "
                    "halted | ECC fatal | emulator == Logisim |\n|---|---|---|---|---|---|---|---|---|---|\n")
            f.write("\n".join(rows) + "\n")
    print("\nALL SCENARIOS MATCH" if ok_all else "\nSOME SCENARIOS DIFFER")
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
