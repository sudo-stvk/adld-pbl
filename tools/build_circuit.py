"""
Generates SiliconShield-X.circ (Logisim-Evolution 3.7.2-5.0.0+ compatible).

usage: python build_circuit.py OUT.circ PROGRAM.hex [PIN=value ...]
   PIN=value replaces an input switch of the main circuit by a constant (used for headless tests).
"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from circ import Circuit, Project
import isa

BUILD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "build")
os.makedirs(BUILD, exist_ok=True)


def rom_contents(addr_bits, data_bits, words):
    words = list(words) + [0] * ((1 << addr_bits) - len(words))
    last = len(words)
    while last > 0 and words[last - 1] == 0:
        last -= 1
    toks = [format(w, "x") for w in words[:last]]
    if last < len(words):
        toks.append(f"{len(words) - last}*0")
    lines = [" ".join(toks[i:i + 8]) for i in range(0, len(toks), 8)]
    return f"addr/data: {addr_bits} {data_bits}\n" + "\n".join(lines) + "\n"


# =================================================================================================
def build(program_words, overrides=None, ui_mode="pacman"):
    overrides = overrides or {}
    P = Project()

    # ---------------------------------------------------------------------------------------------
    # ALU16 : one 16-bit ALU.  OP: 0 ADD 1 SUB 2 AND 3 OR 4 XOR 5 SLL 6 SRL 7 SRA
    alu = P.add(Circuit("ALU16"))
    c = alu
    c.at(200, 60)
    c.text(400, 30, "ALU16 - one 16-bit arithmetic/logic unit (OP: 0 ADD 1 SUB 2 AND 3 OR 4 XOR 5 SLL 6 SRL 7 SRA)")
    c.pin_in("A", 16); c.pin_in("B", 16); c.pin_in("OP", 3)
    c.col(260)
    c.split("OP", 3, ["op0", "op1", "op2"])
    c.splitg("B", 16, [(0, 3, "shamt"), (4, 15, None)])
    c.not_("op1", "nop1"); c.not_("op2", "nop2")
    c.col()
    c.and_(["op0", "nop1", "nop2"], "isSub")
    c.and_(["nop1", "nop2"], "isArith")
    c.not_("B", "nB", 16)
    c.mux(["B", "nB"], "isSub", "Bx", 16)
    c.col()
    c.adder("A", "Bx", "SUM", 16, cin="isSub", cout="cout")
    c.and_(["A", "B"], "AND", 16)
    c.or_(["A", "B"], "OR", 16)
    c.xor_(["A", "B"], "XOR", 16)
    for nm, sh in (("SLL", "ll"), ("SRL", "lr"), ("SRA", "ar")):
        if os.environ.get("BENCH_NOSH"):
            c.const(0, 16, nm); continue
        s = c.put("Arithmetic", "Shifter", width=16, shift=sh)
        c.wire_up(s, {0: "A", 1: "shamt", 2: nm})
    c.col()
    c.mux(["SUM", "SUM", "AND", "OR", "XOR", "SLL", "SRL", "SRA"], "OP", "Y", 16)
    if os.environ.get("BENCH_NOV"):
        c.const(0, 1, "Vi")
    else:
        c.splitg("A", 16, [(0, 14, None), (15, 15, "a15")])
        c.splitg("Bx", 16, [(0, 14, None), (15, 15, "b15")])
        c.splitg("SUM", 16, [(0, 14, None), (15, 15, "s15")])
        c.col()
        c.gate("XNOR Gate", ["a15", "b15"], "sameSign")
        c.xor_(["s15", "a15"], "signChanged")
        c.and_(["sameSign", "signChanged", "isArith"], "Vi")
    c.and_(["cout", "isArith"], "Ci")
    c.col()
    c.pin_out("Y", 16); c.pin_out("C", 1, net="Ci"); c.pin_out("V", 1, net="Vi")

    # ---------------------------------------------------------------------------------------------
    # VOTER16 : bitwise 2-of-3 majority  Y = AB + BC + CA
    vot = P.add(Circuit("VOTER16"))
    c = vot
    c.at(200, 60)
    c.text(300, 30, "Majority voter: Y = AB + BC + CA (bitwise on 16 bits)")
    c.pin_in("A", 16); c.pin_in("B", 16); c.pin_in("C", 16)
    c.col(260)
    c.and_(["A", "B"], "ab", 16); c.and_(["B", "C"], "bc", 16); c.and_(["C", "A"], "ca", 16)
    c.col()
    c.or_(["ab", "bc", "ca"], "Yv", 16)
    c.col()
    c.pin_out("Y", 16, net="Yv")

    # ---------------------------------------------------------------------------------------------
    # TMR_ALU : three ALUs + fault injection + voter + disagreement detection + bypass
    tmr = P.add(Circuit("TMR_ALU"))
    c = tmr
    c.at(200, 60)
    c.text(500, 30, "Triple Modular Redundancy: three identical ALUs, faults injected after ALU-A / ALU-B, majority voted")
    c.pin_in("A", 16); c.pin_in("B", 16); c.pin_in("OP", 3)
    c.pin_in("FAULT_A"); c.pin_in("FAULT_B"); c.pin_in("FAULT_MASK", 16); c.pin_in("PROT_OFF")
    P.probe_sub(alu, BUILD)
    P.probe_sub(vot, BUILD)
    c.col(300)
    for k in "ABC":
        u = c.putsub(alu, label=f"U_ALU_{k}")
        c.wire_up(u, {"A": "A", "B": "B", "OP": "OP", "Y": f"y{k}", "C": f"c{k}", "V": f"v{k}"})
    c.const(0, 16, "zero16")
    c.col()
    c.mux(["zero16", "FAULT_MASK"], "FAULT_A", "maskA", 16)
    c.mux(["zero16", "FAULT_MASK"], "FAULT_B", "maskB", 16)
    c.xor_(["yA", "maskA"], "yAf", 16)
    c.xor_(["yB", "maskB"], "yBf", 16)
    c.col()
    v = c.putsub(vot, label="U_VOTER")
    c.wire_up(v, {"A": "yAf", "B": "yBf", "C": "yC", "Y": "yV"})
    c.text(c.cx + 60, c.cy + 10, "flag voters (C, V)", 12)
    for f in "cv":
        c.and_([f"{f}A", f"{f}B"], f"{f}ab"); c.and_([f"{f}B", f"{f}C"], f"{f}bc"); c.and_([f"{f}C", f"{f}A"], f"{f}ca")
        c.or_([f"{f}ab", f"{f}bc", f"{f}ca"], f"{f}V")
    c.col()
    for k, y in (("A", "yAf"), ("B", "yBf"), ("C", "yC")):
        c.cmp_eq(y, "yV", f"yeq{k}", 16)
        c.gate("XNOR Gate", [f"c{k}", "cV"], f"ceq{k}")
        c.gate("XNOR Gate", [f"v{k}", "vV"], f"veq{k}")
        c.and_([f"yeq{k}", f"ceq{k}", f"veq{k}"], f"ok{k}")
    c.col()
    c.nand_(["okA", "okB", "okC"], "mism")
    c.not_("okA", "badA"); c.not_("okB", "badB"); c.not_("okC", "badC")
    c.mux(["yV", "yAf"], "PROT_OFF", "Yo", 16)
    c.mux(["cV", "cA"], "PROT_OFF", "Co", 1)
    c.mux(["vV", "vA"], "PROT_OFF", "Vo", 1)
    c.col()
    c.pin_out("Y", 16, net="Yo"); c.pin_out("C", 1, net="Co"); c.pin_out("V", 1, net="Vo")
    c.pin_out("MISMATCH", 1, net="mism")
    c.pin_out("BAD_A", 1, net="badA"); c.pin_out("BAD_B", 1, net="badB"); c.pin_out("BAD_C", 1, net="badC")

    # ---------------------------------------------------------------------------------------------
    # ECC_ENC : 16 data bits -> 22-bit SECDED codeword
    enc = P.add(Circuit("ECC_ENC"))
    c = enc
    c.at(200, 60)
    c.text(450, 30, "SECDED encoder: Hamming(21,16) check bits at positions 1,2,4,8,16 + overall parity at bit 0")
    c.pin_in("D", 16)
    c.col(200)
    c.split("D", 16, [f"d{i}" for i in range(16)])
    c.col()
    pnames = {}
    for k, ppos in enumerate(isa.PARITY_POS):
        ins = [f"d{i}" for i, pos in enumerate(isa.DATA_POS) if pos & (1 << k)]
        c.xor_(ins, f"p{k}")
        pnames[ppos] = f"p{k}"
    c.col()
    cwnet = {}
    for i, pos in enumerate(isa.DATA_POS):
        cwnet[pos] = f"d{i}"
    cwnet.update(pnames)
    c.xor_([cwnet[j] for j in range(1, 22)], "pall")
    cwnet[0] = "pall"
    c.col()
    c.split("CWbus", 22, [cwnet[j] for j in range(22)])
    c.col(200)
    c.pin_out("CW", 22, net="CWbus")

    # ---------------------------------------------------------------------------------------------
    # ECC_DEC : codeword -> corrected data, raw data, SEC, DED
    dec = P.add(Circuit("ECC_DEC"))
    c = dec
    c.at(200, 60)
    c.text(500, 30, "SECDED decoder: syndrome locates a single-bit error (corrected); syndrome!=0 with even parity = double error")
    c.pin_in("CW", 22)
    c.col(200)
    c.split("CW", 22, [f"w{j}" for j in range(22)])
    c.col()
    for k in range(5):
        c.xor_([f"w{j}" for j in range(1, 22) if j & (1 << k)], f"s{k}")
    c.xor_([f"w{j}" for j in range(22)], "P")
    c.col()
    c.split("syn", 5, [f"s{k}" for k in range(5)])
    d = c.put("Plexers", "Decoder", select=5, enable="true", facing="east")
    c.connect(d, "Select", "syn"); c.connect(d, "Enable", "P")
    for j in range(1, 22):
        c.connect(d, f"Output {j}", f"m{j}")
    c.col()
    c.const(0, 1, "zero1")
    c.split("mask", 22, ["zero1"] + [f"m{j}" for j in range(1, 22)])
    c.xor_(["CW", "mask"], "CWfix", 22)
    c.col()
    c.split("CWfix", 22, [f"f{j}" if j in isa.DATA_POS else None for j in range(22)])
    c.col()
    c.split("Dfix", 16, [f"f{pos}" for pos in isa.DATA_POS])
    c.split("Draw", 16, [f"w{pos}" for pos in isa.DATA_POS])
    c.or_([f"s{k}" for k in range(5)], "synNZ")
    c.not_("P", "nP")
    c.and_(["synNZ", "nP"], "ded")
    c.col()
    c.pin_out("D", 16, net="Dfix"); c.pin_out("D_RAW", 16, net="Draw")
    c.pin_out("SEC", 1, net="P"); c.pin_out("DED", 1, net="ded")

    # ---------------------------------------------------------------------------------------------
    # ECC_RAM : 1K x 22 RAM with encoder, fault injection on the stored word, decoder and bypass
    P.probe_sub(enc, BUILD); P.probe_sub(dec, BUILD)
    eram = P.add(Circuit("ECC_RAM"))
    c = eram
    c.at(200, 60)
    c.text(500, 30, "ECC-protected data RAM: 1024 words x 22 bits (16 data + 6 SECDED check bits)")
    c.pin_in("clk"); c.pin_in("ADDR", 10); c.pin_in("WDATA", 16); c.pin_in("WE")
    c.pin_in("FLIP1"); c.pin_in("FLIP2"); c.pin_in("PROT_OFF")
    c.col(260)
    e = c.putsub(enc, label="U_ENC"); c.wire_up(e, {"D": "WDATA", "CW": "cwIn"})
    c.or_(["FLIP1", "FLIP2"], "f5")
    c.const(0, 1, "z1")
    c.col()
    r = c.put("Memory", "RAM", addrWidth=10, dataWidth=22, enables="line", label="DATA_RAM", labelvisible="true")
    c.wire_up(r, {"Address": "ADDR", "Input": "cwIn", "Store": "WE", "Clock": "clk", "Data": "cwOut"})
    c.col()
    bits = ["z1"] * 22
    bits[5] = "f5"; bits[12] = "FLIP2"
    c.split("fmask", 22, bits)
    c.xor_(["cwOut", "fmask"], "cwRead", 22)
    dd = c.putsub(dec, label="U_DEC")
    c.wire_up(dd, {"CW": "cwRead", "D": "dFix", "D_RAW": "dRaw", "SEC": "sec", "DED": "ded"})
    c.col()
    c.mux(["dFix", "dRaw"], "PROT_OFF", "rdata", 16)
    c.not_("PROT_OFF", "prot")
    c.and_(["sec", "prot"], "secO"); c.and_(["ded", "prot"], "dedO")
    c.col()
    c.pin_out("RDATA", 16, net="rdata"); c.pin_out("SEC", 1, net="secO"); c.pin_out("DED", 1, net="dedO")

    # ---------------------------------------------------------------------------------------------
    # REGFILE : r0 = 0, r1..r7 + 7x16 shadow bank (SV = checkpoint save, RS = atomic DED restore)
    rf = P.add(Circuit("REGFILE"))
    c = rf
    c.at(200, 60)
    c.text(460, 30, "Register file: 8 x 16 bit (r0=0) + shadow checkpoint bank (SV=save, RS=atomic DED rollback)")
    c.pin_in("clk"); c.pin_in("WE"); c.pin_in("WA", 3); c.pin_in("WD", 16)
    c.pin_in("RA1", 3); c.pin_in("RA2", 3); c.pin_in("SV"); c.pin_in("RS")
    c.col(260)
    d = c.put("Plexers", "Decoder", select=3, enable="true", facing="east")
    c.connect(d, "Select", "WA"); c.connect(d, "Enable", "WE")
    for k in range(1, 8):
        c.connect(d, f"Output {k}", f"e{k}")
    c.const(0, 16, "zero16")
    c.col()
    for k in range(1, 8):
        c.mux(["WD", f"sh{k}"], "RS", f"wd{k}", 16)
        c.or_([f"e{k}", "RS"], f"we{k}")
        if k == 4:
            c.col(260)
    c.col(260)
    for k in range(1, 8):
        c.reg(f"wd{k}", f"r{k}", "clk", 16, en=f"we{k}", label=f"REG_R{k}")
        if k == 4:
            c.col(260)
    c.col(260)
    for k in range(1, 8):
        c.reg(f"r{k}", f"sh{k}", "clk", 16, en="SV", label=f"SH_R{k}")
        if k == 4:
            c.col(260)
    c.col(260)
    regs = ["zero16"] + [f"r{k}" for k in range(1, 8)]
    c.mux(regs, "RA1", "rd1", 16)
    c.mux(regs, "RA2", "rd2", 16)
    c.col()
    c.pin_out("RD1", 16, net="rd1"); c.pin_out("RD2", 16, net="rd2")
    for k in range(1, 8):
        c.pin_out(f"R{k}", 16, net=f"r{k}")

    # ---------------------------------------------------------------------------------------------
    # CONTROL : 128 x 19 control ROM addressed by {opcode, funct}
    ctl = P.add(Circuit("CONTROL"))
    c = ctl
    c.at(200, 60)
    c.text(400, 30, "Control unit: microcode ROM, address = opcode(4) : funct(3), 19-bit control word")
    c.pin_in("INSTR", 16)
    c.col(220)
    c.splitg("INSTR", 16, [(0, 2, "fn"), (3, 11, None), (12, 15, "op")])
    c.splitg("addr", 7, [(0, 2, "fn"), (3, 6, "op")])
    c.col()
    rom = c.put("Memory", "ROM", addrWidth=7, dataWidth=isa.CTRL_WIDTH, label="CONTROL_ROM", labelvisible="true",
                contents=rom_contents(7, isa.CTRL_WIDTH, isa.control_rom()))
    c.wire_up(rom, {"Address": "addr", "Data": "cw"})
    c.col()
    c.splitg("cw", isa.CTRL_WIDTH, [(lsb, lsb + w - 1, name) for name, lsb, w in isa.CTRL_FIELDS])
    c.col(220)
    for name, lsb, w in isa.CTRL_FIELDS:
        c.pin_out(name, w)

    # ---------------------------------------------------------------------------------------------
    # CPU : single-cycle Harvard datapath + Timer IRQ/RETI + DED shadow-register rollback
    for sc in (tmr, eram, rf, ctl):
        P.probe_sub(sc, BUILD)
    cpu = P.add(Circuit("CPU"))
    c = cpu
    c.at(200, 60)
    c.text(650, 30, "SiliconShield-X CPU: 16-bit Harvard RISC + TMR ALU + SECDED RAM + IRQ/RETI + DED Rollback")
    for nm, w in (("clk", 1), ("INSTR", 16), ("IO_RDATA", 16), ("PROT_OFF", 1), ("FAULT_A", 1), ("FAULT_B", 1),
                  ("FAULT_MASK", 16), ("MEM_FLIP1", 1), ("MEM_FLIP2", 1), ("IRQ", 1), ("CHKPT", 1)):
        c.pin_in(nm, w)
    # --- column: fetch / decode
    c.col(300)
    c.reg("nextPC", "PC", "clk", 16, en="run", label="PC_REG")
    c.const(1, 16, "one16")
    c.adder("PC", "one16", "npc", 16)
    c.splitg("INSTR", 16, [(0, 2, None), (3, 5, "rt"), (6, 8, "rs"), (9, 11, "rd"), (12, 15, "op4")])
    c.splitg("INSTR", 16, [(0, 5, "imm6"), (6, 15, None)])
    c.splitg("INSTR", 16, [(0, 7, "imm8"), (8, 15, None)])
    c.splitg("INSTR", 16, [(0, 8, "off9"), (9, 15, None)])
    c.const(isa.OPS["RETI"], 4, "opRetiC")
    c.cmp_eq("op4", "opRetiC", "isReti", 4)
    # --- column: control
    c.col()
    u = c.putsub(ctl, label="U_CONTROL")
    m = {"INSTR": "INSTR"}
    for name, lsb, w in isa.CTRL_FIELDS:
        m[name] = name
    c.wire_up(u, m)
    # --- column: immediates + operand selection
    c.col()
    b = c.put("Wiring", "Bit Extender", in_width=6, out_width=16, type="sign"); c.wire_up(b, {1: "imm6", 0: "imm6s"})
    b = c.put("Wiring", "Bit Extender", in_width=8, out_width=16, type="zero"); c.wire_up(b, {1: "imm8", 0: "imm8z"})
    c.const(0, 8, "zero8")
    c.splitg("imm8hi", 16, [(0, 7, "zero8"), (8, 15, "imm8")])
    b = c.put("Wiring", "Bit Extender", in_width=9, out_width=16, type="sign"); c.wire_up(b, {1: "off9", 0: "off9s"})
    c.mux(["imm6s", "imm8z", "imm8hi", "off9s"], "IMMSEL", "imm", 16)
    c.mux(["rs", "rd"], "RS1SEL", "ra1", 3)
    c.mux(["rt", "rd"], "RS2SEL", "ra2", 3)
    # --- column: register file (with shadow bank SV/RS)
    c.col()
    u = c.putsub(rf, label="U_REGFILE")
    c.wire_up(u, {"clk": "clk", "WE": "regWE", "WA": "rd", "WD": "wb", "RA1": "ra1", "RA2": "ra2",
                  "SV": "chkptSave", "RS": "rbTrig",
                  "RD1": "rd1", "RD2": "rd2", **{f"R{k}": f"R{k}" for k in range(1, 8)}})
    c.const(0, 16, "zero16")
    c.mux(["rd1", "zero16"], "AZERO", "aluA", 16)
    c.mux(["rd2", "imm"], "ALUSRC", "aluB", 16)
    # --- column: TMR ALU + flags + IRQ/Shadow flags
    c.col()
    u = c.putsub(tmr, label="U_TMR_ALU")
    c.wire_up(u, {"A": "aluA", "B": "aluB", "OP": "ALUOP", "FAULT_A": "FAULT_A", "FAULT_B": "FAULT_B",
                  "FAULT_MASK": "FAULT_MASK", "PROT_OFF": "PROT_OFF", "Y": "Y", "C": "fc", "V": "fv",
                  "MISMATCH": "mism", "BAD_A": "badA", "BAD_B": "badB", "BAD_C": "badC"})
    c.cmp_eq("Y", "zero16", "fz", 16)
    c.splitg("Y", 16, [(0, 7, "ylo8"), (8, 15, "yhi8")])
    c.splitg("Y", 16, [(0, 9, "ylo10"), (10, 14, None), (15, 15, "fn")])
    c.split("flagsD", 4, ["fz", "fn", "fc", "fv"])
    c.mux(["flagsD", "eFlags"], "isRetiRun", "fl1", 4)
    c.mux(["fl1", "shFlags"], "rbTrig", "flFinal", 4)
    c.and_(["FLAGWE", "run", "noIrq", "noDed"], "flagWEnorm")
    c.or_(["flagWEnorm", "isRetiRun", "rbTrig"], "flagWE")
    c.reg("flFinal", "FLAGS", "clk", 4, en="flagWE", label="FLAGS_ZNCV")
    c.split("FLAGS", 4, ["Z", "N", "C", "V"])
    # --- column: branch unit + IRQ/RETI + Rollback PC selection
    c.col()
    c.xor_(["N", "V"], "lt")
    c.not_("lt", "ge"); c.not_("Z", "nz"); c.not_("C", "nc")
    c.and_(["nz", "ge"], "gt")
    c.const(1, 1, "one1")
    c.mux(["one1", "Z", "nz", "lt", "ge", "gt", "nc", "C"], "rd", "condOK", 1)
    c.adder("npc", "off9s", "btarget", 16)
    c.and_(["BRANCH", "condOK"], "brTaken")
    c.or_(["brTaken", "JUMP"], "taken")
    c.mux(["npc", "btarget"], "taken", "next1", 16)
    c.mux(["next1", "rd1"], "JR", "pcNorm", 16)
    c.const(isa.IRQ_VECTOR, 16, "irqVec")
    c.mux(["pcNorm", "EPC"], "isRetiRun", "pc1", 16)
    c.mux(["pc1", "irqVec"], "takeIrq", "pc2", 16)
    c.mux(["pc2", "shPC"], "rbTrig", "nextPC", 16)
    # --- column: IRQ/EPC + Checkpoint/Rollback control registers
    c.col()
    c.not_("HALT", "noHalt")
    c.not_("irqMasked", "IE")
    c.and_(["IRQ", "IE", "run", "noHalt"], "takeIrq")
    c.not_("takeIrq", "noIrq")
    c.and_(["isReti", "run", "noIrq", "noRb"], "isRetiRun")
    c.not_("isRetiRun", "noReti")
    c.and_(["irqMasked", "noReti"], "irqMaskKeep")
    c.or_(["irqMaskKeep", "takeIrq"], "irqMaskD")
    c.reg("irqMaskD", "irqMasked", "clk", 1, en="run", label="IRQ_MASK_FF")
    c.reg("PC", "EPC", "clk", 16, en="takeIrq", label="EPC_REG")
    c.reg("FLAGS", "eFlags", "clk", 4, en="takeIrq", label="EFLAGS_REG")
    c.and_(["CHKPT", "run", "noIrq"], "chkptSave")
    c.or_(["chkptValid", "chkptSave"], "chkptVD")
    c.reg("chkptVD", "chkptValid", "clk", 1, label="CHKPT_V_FF")
    c.reg("npc", "shPC", "clk", 16, en="chkptSave", label="SH_PC")
    c.reg("FLAGS", "shFlags", "clk", 4, en="chkptSave", label="SH_FLAGS")
    # --- column: data memory + MMIO decode
    c.col()
    c.const(0xFF, 8, "ff8")
    c.cmp_eq("yhi8", "ff8", "isIO", 8)
    c.not_("isIO", "isRAM")
    c.and_(["MEMWR", "isRAM", "run", "noIrq"], "ramWE0")
    c.and_(["ramWE0", "noRb"], "ramWE")
    c.and_(["MEMRD", "isRAM", "noIrq"], "ramRD")
    c.and_(["ramRD", "run"], "ramRDrun")
    u = c.putsub(eram, label="U_ECC_RAM")
    c.wire_up(u, {"clk": "clk", "ADDR": "ylo10", "WDATA": "rd2", "WE": "ramWE", "FLIP1": "MEM_FLIP1",
                  "FLIP2": "MEM_FLIP2", "PROT_OFF": "PROT_OFF", "RDATA": "mdata", "SEC": "sec", "DED": "ded"})
    c.and_(["ramRD", "ded", "run"], "dedEv")
    c.and_(["ramRD", "sec", "run"], "secEv")
    c.and_(["dedEv", "chkptValid"], "rbTrig")
    c.not_("chkptValid", "noChkpt")
    c.and_(["dedEv", "noChkpt"], "dedFatalEv")
    c.not_("rbTrig", "noRb")
    # --- column: write-back, halt, counters, IO
    c.col()
    c.mux(["mdata", "IO_RDATA"], "isIO", "loadData", 16)
    c.mux(["Y", "loadData", "npc", "zero16"], "WBSEL", "wb", 16)
    c.not_("dedEv", "noDed")
    c.and_(["REGWE", "run", "noDed", "noIrq"], "regWE")
    c.or_(["halted", "HALT", "dedFatalEv"], "haltD")
    c.reg("haltD", "halted", "clk", 1, label="HALT_FF")
    c.not_("halted", "run")
    c.or_(["dedLatched", "dedFatalEv"], "dedD")
    c.reg("dedD", "dedLatched", "clk", 1, label="ECC_FATAL_FF")
    c.and_(["MEMWR", "isIO", "run", "noIrq"], "ioWE0")
    c.and_(["ioWE0", "noRb"], "ioWE")
    c.and_(["MEMRD", "isIO", "run", "noIrq"], "ioRE0")
    c.and_(["ioRE0", "noRb"], "ioRE")
    c.not_("PROT_OFF", "protOn")
    c.and_(["mism", "run", "protOn"], "mismEv")
    c.col()
    for nm, en in (("TMR_MASKED", "mismEv"), ("ECC_CORRECTED", "secEv"),
                   ("CYCLES", "run"), ("ROLLBACKS", "rbTrig")):
        k = c.put("Memory", "Counter", width=16, max="0xffff", label=nm, appearance="classic")
        c.wire_up(k, {"Clock": "clk", "Enable": en, "Up Down": "one1", "Load": "zero1", "Clear": "zero1",
                      "Output": "cnt_" + nm})
    c.const(0, 1, "zero1")
    c.col()
    outs = [("PC", 16, "PC"), ("IO_ADDR", 8, "ylo8"), ("IO_WDATA", 16, "rd2"), ("IO_WE", 1, "ioWE"),
            ("IO_RE", 1, "ioRE"), ("HALTED", 1, "halted"), ("ECC_FATAL", 1, "dedLatched"),
            ("MISMATCH", 1, "mism"), ("BAD_A", 1, "badA"), ("BAD_B", 1, "badB"), ("BAD_C", 1, "badC"),
            ("ECC_FIX", 1, "secEv"), ("CNT_TMR", 16, "cnt_TMR_MASKED"), ("CNT_ECC", 16, "cnt_ECC_CORRECTED"),
            ("CNT_CYC", 16, "cnt_CYCLES"), ("FLAGS", 4, "FLAGS")]
    outs += [(f"R{k}", 16, f"R{k}") for k in range(1, 8)]
    outs += [("CNT_RB", 16, "cnt_ROLLBACKS"), ("RAM_RD", 1, "ramRDrun")]
    for nm, w, net in outs:
        c.pin_out(nm, w, net=net)

    # ---------------------------------------------------------------------------------------------
    # main : compact top-left Demo Panel (<= 1300x800) with seamless 4x4 128x128 wall + internal below
    P.probe_sub(cpu, BUILD)
    mn = P.add(Circuit("main"), main=True)
    c = mn
    c.text(640, 20, "SiliconShield-X v2 : 128x128 Tiled Fault-Tolerant RISC  (Simulate > Ticks Enabled, Ctrl+R = reset)", 16)

    # ===== INTERNAL ARCHITECTURE (below Demo Panel, y >= 880; wired first so Probe nets know widths) =====
    c.text(640, 860, "INTERNAL ARCHITECTURE  (Fault Logic, Instruction ROM, CPU, 128x128 Video Decoder, LFSR, Timer)", 14)
    c.at(100, 910)
    # Fault injection edge logic + default mask + SEU_DED one-shot
    c.reg("SEU_A", "seuPrev", "clk", 1, label="SEU_EDGE")
    c.not_("seuPrev", "nSeuPrev")
    c.and_(["SEU_A", "nSeuPrev"], "seuPulse")
    c.or_(["FAULT_A", "seuPulse"], "faultA")
    c.const(0, 16, "zero16")
    c.cmp_eq("FAULT_MASK", "zero16", "maskIsZero", 16)
    c.const(isa.DEFAULT_ALU_FAULT_MASK, 16, "defMask")
    c.mux(["FAULT_MASK", "defMask"], "maskIsZero", "mask", 16)
    c.reg("SEU_DED", "seuDedPrev", "clk", 1, label="SEU_DED_EDGE")
    c.not_("seuDedPrev", "nSeuDedPrev")
    c.and_(["SEU_DED", "nSeuDedPrev"], "seuDedRise")
    c.not_("RAM_RD", "noRamRd")
    c.and_(["seuDedPend", "noRamRd"], "seuDedKeep")
    c.or_(["seuDedKeep", "seuDedRise"], "seuDedPendD")
    c.reg("seuDedPendD", "seuDedPend", "clk", 1, label="SEU_DED_PEND")
    c.or_(["MEM_FLIP2", "seuDedPend"], "effFlip2")

    # Instruction ROM (4K x 16 = 4096 words, 12-bit PC)
    c.col(260)
    rom = c.put("Memory", "ROM", addrWidth=12, dataWidth=16, label="INSTRUCTION_ROM", labelvisible="true",
                contents=rom_contents(12, 16, program_words))
    c.wire_up(rom, {"Address": "pc12", "Data": "INSTR"})
    c.splitg("PC", 16, [(0, 11, "pc12"), (12, 15, None)])

    # CPU core
    c.col(260)
    u = c.putsub(cpu, label="U_CPU")
    c.wire_up(u, {"clk": "clk", "INSTR": "INSTR", "IO_RDATA": "ioRdata", "PROT_OFF": "PROT_OFF",
                  "FAULT_A": "faultA", "FAULT_B": "FAULT_B", "FAULT_MASK": "mask", "MEM_FLIP1": "MEM_FLIP1",
                  "MEM_FLIP2": "effFlip2", "IRQ": "irqSig", "CHKPT": "chkptWE",
                  **{nm: nm for nm, w, net in outs}})
    c.not_("HALTED", "runMain")

    # MMIO address decode (0xFF00 .. 0xFF0B)
    c.col(260)
    c.text(c.cx + 80, c.cy - 20, "MMIO DECODE (FF00..FF0B)", 12)
    mmio_names = ("selPix", "selKey", "selScore", "selTty", "selVidX", "selVidY",
                  "selVidPlot", "selVidRst", "selLfsr", "selTmrPer", "selTmrCtrl", "selChkpt")
    for k, nm in enumerate(mmio_names):
        c.const(k, 8, f"a{k}")
        c.cmp_eq("IO_ADDR", f"a{k}", nm, 8)
        if k == 5:
            c.col(220)
    c.col(240)
    c.and_(["IO_WE", "selPix"], "pixWE_leg")
    c.and_(["IO_RE", "selKey"], "keyRE")
    c.and_(["IO_WE", "selScore"], "scoreWE")
    c.and_(["IO_WE", "selTty"], "ttyWE")
    c.and_(["IO_WE", "selVidX"], "vidXWE")
    c.and_(["IO_WE", "selVidY"], "vidYWE")
    c.and_(["IO_WE", "selVidPlot"], "vidPlotWE")
    c.and_(["IO_WE", "selVidRst"], "vidRstWE")
    c.and_(["IO_WE", "selTmrPer"], "tmrPerWE")
    c.and_(["IO_WE", "selTmrCtrl"], "tmrCtrlWE")
    c.and_(["IO_WE", "selChkpt"], "chkptWE")
    c.const(0, 1, "zero1")

    # 128x128 Tiled Video Engine (7-bit X/Y w/ auto-inc on VID_PLOT + legacy 0xFF00 compat + 4-to-16 decoder + 1-cyc RST)
    c.col(260)
    c.text(c.cx + 80, c.cy - 20, "128x128 TILED VIDEO ENGINE", 12)
    c.splitg("IO_WDATA", 16, [(0, 7, "wLo8"), (8, 15, None)])
    c.const(1, 8, "one8")
    c.adder("vidX8", "one8", "vidXp1", 8)
    c.mux(["vidXp1", "wLo8"], "vidXWE", "vidXD", 8)
    c.or_(["vidXWE", "vidPlotWE"], "vidXEn")
    c.reg("vidXD", "vidX8", "clk", 8, en="vidXEn", label="VID_X_REG")
    c.reg("wLo8", "vidY8", "clk", 8, en="vidYWE", label="VID_Y_REG")
    c.splitg("vidX8", 8, [(0, 4, "vx5"), (5, 6, "vtx"), (7, 7, None)])
    c.splitg("vidY8", 8, [(0, 4, "vy5"), (5, 6, "vty"), (7, 7, None)])
    c.splitg("IO_WDATA", 16, [(0, 4, "legX5"), (5, 9, "legY5"), (10, 15, "legRgb6")])
    c.splitg("IO_WDATA", 16, [(0, 5, "newRgb6"), (6, 15, None)])
    c.const(0, 2, "zero2")
    c.mux(["vx5", "legX5"], "selPix", "vX", 5)
    c.mux(["vy5", "legY5"], "selPix", "vY", 5)
    c.mux(["vtx", "zero2"], "selPix", "tileX", 2)
    c.mux(["vty", "zero2"], "selPix", "tileY", 2)
    c.mux(["newRgb6", "legRgb6"], "selPix", "rgb6", 6)
    c.splitg("tileSel", 4, [(0, 1, "tileX"), (2, 3, "tileY")])
    c.or_(["pixWE_leg", "vidPlotWE"], "pixWE_any")
    c.col(260)
    dec4 = c.put("Plexers", "Decoder", select=4, enable="true", facing="east")
    c.connect(dec4, "Select", "tileSel"); c.connect(dec4, "Enable", "pixWE_any")
    for ti in range(16):
        c.connect(dec4, f"Output {ti}", f"w{ti:x}")
    c.splitg("rgb6", 6, [(0, 1, "cB"), (2, 3, "cG"), (4, 5, "cR")])
    c.split("cR", 2, ["r0", "r1"]); c.split("cG", 2, ["g0", "g1"]); c.split("cB", 2, ["b0", "b1"])
    bits24 = []
    for ch in ("b", "g", "r"):
        bits24 += [f"{ch}{i % 2}" for i in range(8)]
    c.split("vD", 24, bits24)
    c.const(1, 1, "one1")
    c.reg("one1", "booted", "clk", 1, label="BOOTED")
    c.not_("booted", "notBoot")
    c.or_(["notBoot", "vidRstWE"], "vR")

    # 16-bit Galois LFSR (taps 16,14,13,11 -> 0xB400, reset seed 0xACE1) + Timer + Keyboard/Score/TTY
    c.col(260)
    c.text(c.cx + 80, c.cy - 20, "16-BIT GALOIS LFSR (FF08)", 12)
    c.reg("lfsrRawD", "lfsrRaw", "clk", 16, en="runMain", label="LFSR_REG")
    c.const(isa.LFSR_SEED, 16, "lfsrSeed")
    c.xor_(["lfsrRaw", "lfsrSeed"], "lfsrVal", 16)
    c.splitg("lfsrVal", 16, [(0, 0, "lfsrLsb"), (1, 15, "lfsrHi15")])
    c.splitg("lfsrShr", 16, [(0, 14, "lfsrHi15"), (15, 15, "zero1")])
    c.const(isa.LFSR_POLY, 16, "lfsrPoly")
    c.mux(["zero16", "lfsrPoly"], "lfsrLsb", "lfsrMask", 16)
    c.xor_(["lfsrShr", "lfsrMask"], "lfsrNxt", 16)
    c.xor_(["lfsrNxt", "lfsrSeed"], "lfsrRawD", 16)

    c.col(260)
    c.text(c.cx + 80, c.cy - 20, "PROGRAMMABLE TIMER (FF09/FF0A)", 12)
    c.reg("IO_WDATA", "tmrPer", "clk", 16, en="tmrPerWE", label="TIMER_PERIOD")
    c.cmp_eq("tmrPer", "zero16", "tmrZero", 16)
    c.not_("tmrZero", "tmrEn")
    c.const(1, 16, "one16")
    c.adder("tmrCnt", "one16", "tmrCntP1", 16)
    c.cmp_eq("tmrCntP1", "tmrPer", "tmrMatch", 16)
    c.and_(["tmrMatch", "tmrEn", "runMain"], "tFire")
    c.or_(["tFire", "tmrPerWE"], "tmrCntRst")
    c.mux(["tmrCntP1", "zero16"], "tmrCntRst", "tmrCntD", 16)
    c.and_(["tmrEn", "runMain"], "tmrRun")
    c.or_(["tmrRun", "tmrPerWE"], "tmrCntEn")
    c.reg("tmrCntD", "tmrCnt", "clk", 16, en="tmrCntEn", label="TIMER_CNT")
    c.splitg("IO_WDATA", 16, [(0, 0, "wBit0"), (1, 1, "wBit1"), (2, 15, None)])
    c.reg("wBit0", "tmrIE", "clk", 1, en="tmrCtrlWE", label="TIMER_IE")
    c.and_(["tmrCtrlWE", "wBit1"], "irqAck")
    c.not_("irqAck", "noAck")
    c.and_(["irqPend", "noAck"], "irqKeep")
    c.or_(["irqKeep", "tFire"], "irqPendD")
    c.reg("irqPendD", "irqPend", "clk", 1, label="IRQ_PENDING")
    c.and_(["irqPend", "tmrIE"], "irqSig")

    c.col(260)
    c.const(0, 14, "zero14")
    c.splitg("tmrStatus16", 16, [(0, 0, "tmrIE"), (1, 1, "irqPend"), (2, 15, "zero14")])
    b = c.put("Wiring", "Bit Extender", in_width=7, out_width=16, type="zero"); c.wire_up(b, {1: "keyData", 0: "key16"})
    c.mux(["zero16", "key16"], "keyAvail", "keyVal", 16)
    c.mux(["zero16", "keyVal"], "selKey", "rd0", 16)
    c.mux(["rd0", "lfsrVal"], "selLfsr", "rd1", 16)
    c.mux(["rd1", "tmrStatus16"], "selTmrCtrl", "ioRdata", 16)
    c.reg("IO_WDATA", "score", "clk", 16, en="scoreWE", label="SCORE_REG")
    c.splitg("score", 16, [(0, 3, "sc0"), (4, 7, "sc1"), (8, 11, "sc2"), (12, 15, "sc3")])
    c.splitg("IO_WDATA", 16, [(0, 6, "ttyChar"), (7, 15, None)])

    if "MAXCYC" in overrides:   # headless test outputs
        c.col(240)
        c.const(int(overrides["MAXCYC"]), 16, "maxcyc")
        cc = c.put("Arithmetic", "Comparator", width=16, mode="unsigned")
        c.wire_up(cc, {0: "CNT_CYC", 1: "maxcyc", 3: "cycEq"})
        c.or_(["HALTED", "cycEq"], "haltT")
        c.pin_out("halt", 1, net="haltT")
        for nm in ("CNT_CYC", "CNT_TMR", "CNT_ECC", "HALTED", "ECC_FATAL", "R1", "CNT_RB"):
            c.pin_out("T_" + nm, 16 if nm.startswith(("CNT", "R")) else 1, net=nm)

    # ===== TOP-LEFT DEMO PANEL (fits cleanly inside <= 1300 x 800 px at 100% zoom) ===============
    # Ergonomic layout:
    #   Far-left  (x =  20..270): Fault Injection switches, Clock, Status LEDs & Registers
    #   Center    (x = 290..565): Scoreboard + Keyboard (directly beside Display!), Telemetry & TTY
    #   Right     (x = 580..1234): Seamless 0-gap 4x4 128x128 Display Wall (scale=5, dx=160, dy=160)
    c.text(140, 50, "FAULT INJECTION", 12)
    sw = [("PROT_OFF", 1, 130, 80, "bypass TMR+ECC"),
          ("FAULT_A", 1, 130, 110, "corrupt ALU-A"),
          ("FAULT_B", 1, 130, 140, "corrupt ALU-B"),
          ("SEU_A", 1, 130, 170, "1-cyc ALU upset"),
          ("FAULT_MASK", 16, 190, 210, "0=0x0004"),
          ("MEM_FLIP1", 1, 130, 260, "1-bit RAM (SEC)"),
          ("MEM_FLIP2", 1, 130, 290, "2-bit RAM (DED)"),
          ("SEU_DED", 1, 130, 320, "1-shot DED rb")]
    for nm, w, px, py, desc in sw:
        if nm in overrides and nm != "MAXCYC":
            c.const(int(overrides[nm]), w, nm, xy=(px, py))
        else:
            c.pin_in(nm, w, xy=(px, py))
        c.text(px + (90 if w == 1 else 60), py, desc, 10, bold=False)
    clk_comp = c.add("Wiring", "Clock", 130, 360, label="CLK")
    c.connect(clk_comp, 0, "clk")
    c.text(220, 360, "clock (Ctrl+K)", 10, bold=False)

    # Status LEDs & Register probes below fault switches (far left)
    c.text(140, 410, "FAULT LEDS & REGS", 12)
    leds = [("HALTED", "#ff0000"), ("ECC_FATAL", "#ff0000"), ("MISMATCH", "#ffa000"), ("BAD_A", "#ffa000"),
            ("BAD_B", "#ffa000"), ("BAD_C", "#ffa000"), ("ECC_FIX", "#00c000")]
    for idx, (nm, col) in enumerate(leds):
        l = c.add("IO", "LED", 90, 440 + 30 * idx, color=col, label=nm, facing="west")
        c.connect(l, 0, nm)
    for k in range(1, 8):
        c.probe(f"R{k}", f"R{k}", xy=(220, 440 + 40 * (k - 1)))
    if "MAXCYC" not in overrides:
        c.pin_out("halt", 1, net="HALTED", xy=(90, 680))

    # --- Center column (directly next to the 128x128 Display Wall!): Scoreboard, Keyboard, Telemetry, TTY
    if ui_mode == "pong":
        c.text(360, 60, "WHITE", 12); c.text(430, 110, "VS", 12); c.text(500, 60, "BLUE", 12)
    else:
        c.text(360, 60, "SCORE", 12); c.text(430, 110, "|", 14); c.text(500, 60, "LIVES", 12)
    for hx, net, col in ((340, "sc3", "#222222"), (390, "sc2", "#222222"),
                         (460, "sc1", "#0099cc"), (510, "sc0", "#0099cc")):
        h = c.add("IO", "Hex Digit Display", hx, 130, color=col)
        c.connect(h, "Data", net)

    kb_hint = {"bricks": "KEYBOARD (a / d)", "pong": "KEYBOARD (w / s)"}.get(ui_mode, "KEYBOARD (w / a / s / d)")
    c.text(430, 210, kb_hint, 12)
    kb = c.add("IO", "Keyboard", 360, 250)
    c.wire_up(kb, {"Clock": "clk", "Read enable": "keyRE", "Clear": "zero1", "Available": "keyAvail",
                   "Data": "keyData"})

    c.text(430, 390, "COUNTERS & TELEMETRY", 12)
    for idx, nm in enumerate(("PC", "INSTR", "CNT_CYC", "FLAGS")):
        c.probe(nm, nm, xy=(350, 420 + 40 * idx))
    for idx, (nm, lbl) in enumerate((("CNT_TMR", "CNT_TMR"), ("CNT_ECC", "CNT_ECC"), ("CNT_RB", "CNT_ROLLBACK"))):
        c.probe(nm, lbl, xy=(470, 420 + 40 * idx))

    c.text(440, 580, "TTY OUTPUT (FF03)", 12)
    t = c.add("IO", "TTY", 320, 690, rows=6, cols=32)
    c.wire_up(t, {"Clock": "clk", "Write enable": "ttyWE", "Data": "ttyChar", "Clear": "zero1"})

    # --- Right side (x = 580..1234, y = 46..724): ZERO-GAP SEAMLESS 4x4 128x128 RGB VIDEO WALL
    # scale=5 -> active matrix = 32*5 = 160x160 px (bezel = 7 px, bounds=[-30,-174,174,174]).
    # dx=160, dy=160 -> exact 0-px seam horizontally AND vertically across all 4x4 tiles!
    # All 96 direct zero-stub tunnels are emitted in XML BEFORE all 16 RGB Video tiles so
    # Logisim's LinkedHashSet painter draws the opaque 160x160 tile matrices cleanly over
    # internal row seams (no visible pins/tunnels crossing active pixels!).
    c.text(910, 30, "128 x 128 SEAMLESS DISPLAY WALL (4x4 RGB VIDEO, SCALE=5)", 12)
    wx0, wy0, dx, dy = 610, 220, 160, 160
    tile_comps = []
    for r in range(4):
        for col_i in range(4):
            ti = r * 4 + col_i
            tx, ty = wx0 + col_i * dx, wy0 + r * dy
            v = c.add("IO", "RGB Video", tx, ty, width=32, height=32, scale=5,
                      color="888 RGB (24 bit)", cursor="No Cursor")
            tile_comps.append((v, ti))
    first_tile = tile_comps[0][0]
    for v, ti in tile_comps:
        for port, net in ((0, "vR"), (1, "clk"), (2, f"w{ti:x}"), (3, "vX"), (4, "vY"), (5, "vD")):
            i = v.port(port)
            px, py, w = v.end(i)
            c.nets[net] = w
            from circ import Comp
            tun = Comp(c, "Wiring", "Tunnel", px, py,
                       {"facing": "north", "width": w, "label": net, "labelfont": "SansSerif plain 6"})
            c.comps.insert(c.comps.index(first_tile), tun)
    return P


def load_hex(path):
    words = []
    for line in open(path):
        line = line.split("#")[0].strip()
        if not line or line.startswith("v2.0") or line.startswith("v3.0"):
            continue
        if ":" in line:
            line = line.split(":", 1)[1]
        for t in line.split():
            if "*" in t:
                n, v = t.split("*")
                words += [int(v, 16)] * int(n)
            else:
                words.append(int(t, 16))
    return words


if __name__ == "__main__":
    out, prog = sys.argv[1], sys.argv[2]
    ov = dict(a.split("=") for a in sys.argv[3:])
    P = build(load_hex(prog), ov)
    from circ import lint
    for msg in lint(P):
        print("LINT:", msg)
    P.write(out)
    print("wrote", out)
