"""
Generates SiliconShield-X.circ (Logisim-Evolution 3.7.2).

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
    # trim trailing zeros using run-length syntax
    last = len(words)
    while last > 0 and words[last - 1] == 0:
        last -= 1
    toks = [format(w, "x") for w in words[:last]]
    if last < len(words):
        toks.append(f"{len(words) - last}*0")
    lines = [" ".join(toks[i:i + 8]) for i in range(0, len(toks), 8)]
    return f"addr/data: {addr_bits} {data_bits}\n" + "\n".join(lines) + "\n"


# =================================================================================================
def build(program_words, overrides=None, ui_mode="pong"):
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
    # overflow: operands same sign and result sign differs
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
    # combine 22 bit nets into the codeword bus
    s = c.split("CWbus", 22, [cwnet[j] for j in range(22)])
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
    # REGFILE : r0 = 0, r1..r7 registers, 2 read ports, 1 write port
    rf = P.add(Circuit("REGFILE"))
    c = rf
    c.at(200, 60)
    c.text(400, 30, "Register file: 8 x 16 bit (r0 is constant 0), two read ports, one write port")
    c.pin_in("clk"); c.pin_in("WE"); c.pin_in("WA", 3); c.pin_in("WD", 16); c.pin_in("RA1", 3); c.pin_in("RA2", 3)
    c.col(260)
    d = c.put("Plexers", "Decoder", select=3, enable="true", facing="east")
    c.connect(d, "Select", "WA"); c.connect(d, "Enable", "WE")
    for k in range(1, 8):
        c.connect(d, f"Output {k}", f"e{k}")
    c.const(0, 16, "zero16")
    c.col()
    for k in range(1, 8):
        c.reg("WD", f"r{k}", "clk", 16, en=f"e{k}", label=f"REG_R{k}")
        if k == 4:
            c.col(300)
    c.col()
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
    # CPU : single-cycle Harvard datapath
    for sc in (tmr, eram, rf, ctl):
        P.probe_sub(sc, BUILD)
    cpu = P.add(Circuit("CPU"))
    c = cpu
    c.at(200, 60)
    c.text(600, 30, "SiliconShield-X CPU: 16-bit single-cycle Harvard RISC with TMR ALU and SECDED data memory")
    for nm, w in (("clk", 1), ("INSTR", 16), ("IO_RDATA", 16), ("PROT_OFF", 1), ("FAULT_A", 1), ("FAULT_B", 1),
                  ("FAULT_MASK", 16), ("MEM_FLIP1", 1), ("MEM_FLIP2", 1)):
        c.pin_in(nm, w)
    # --- column: fetch / decode
    c.col(300)
    c.reg("nextPC", "PC", "clk", 16, en="run", label="PC_REG")
    c.const(1, 16, "one16")
    c.adder("PC", "one16", "npc", 16)
    c.splitg("INSTR", 16, [(0, 2, None), (3, 5, "rt"), (6, 8, "rs"), (9, 11, "rd"), (12, 15, None)])
    c.splitg("INSTR", 16, [(0, 5, "imm6"), (6, 15, None)])
    c.splitg("INSTR", 16, [(0, 7, "imm8"), (8, 15, None)])
    c.splitg("INSTR", 16, [(0, 8, "off9"), (9, 15, None)])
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
    # --- column: register file
    c.col()
    u = c.putsub(rf, label="U_REGFILE")
    c.wire_up(u, {"clk": "clk", "WE": "regWE", "WA": "rd", "WD": "wb", "RA1": "ra1", "RA2": "ra2",
                  "RD1": "rd1", "RD2": "rd2", **{f"R{k}": f"R{k}" for k in range(1, 8)}})
    c.const(0, 16, "zero16")
    c.mux(["rd1", "zero16"], "AZERO", "aluA", 16)
    c.mux(["rd2", "imm"], "ALUSRC", "aluB", 16)
    # --- column: TMR ALU + flags
    c.col()
    if os.environ.get("BENCH_NOTMR"):
        u = c.putsub(alu, label="U_ALU")
        c.wire_up(u, {"A": "aluA", "B": "aluB", "OP": "ALUOP", "Y": "Y", "C": "fc", "V": "fv"})
        for nm in ("mism", "badA", "badB", "badC"):
            c.const(0, 1, nm)
    else:
      u = c.putsub(tmr, label="U_TMR_ALU")
      c.wire_up(u, {"A": "aluA", "B": "aluB", "OP": "ALUOP", "FAULT_A": "FAULT_A", "FAULT_B": "FAULT_B",
                  "FAULT_MASK": "FAULT_MASK", "PROT_OFF": "PROT_OFF", "Y": "Y", "C": "fc", "V": "fv",
                  "MISMATCH": "mism", "BAD_A": "badA", "BAD_B": "badB", "BAD_C": "badC"})
    c.cmp_eq("Y", "zero16", "fz", 16)
    c.splitg("Y", 16, [(0, 7, "ylo8"), (8, 15, "yhi8")])
    c.splitg("Y", 16, [(0, 9, "ylo10"), (10, 14, None), (15, 15, "fn")])
    c.split("flagsD", 4, ["fz", "fn", "fc", "fv"])
    c.and_(["FLAGWE", "run"], "flagWE")
    c.reg("flagsD", "FLAGS", "clk", 4, en="flagWE", label="FLAGS_ZNCV")
    c.split("FLAGS", 4, ["Z", "N", "C", "V"])
    # --- column: branch unit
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
    c.mux(["next1", "rd1"], "JR", "nextPC", 16)
    # --- column: data memory + MMIO decode
    c.col()
    c.const(0xFF, 8, "ff8")
    c.cmp_eq("yhi8", "ff8", "isIO", 8)
    c.not_("isIO", "isRAM")
    c.and_(["MEMWR", "isRAM", "run"], "ramWE")
    c.and_(["MEMRD", "isRAM"], "ramRD")
    if os.environ.get("BENCH_NOECC"):
        r = c.put("Memory", "RAM", addrWidth=10, dataWidth=16, enables="line")
        c.wire_up(r, {"Address": "ylo10", "Input": "rd2", "Store": "ramWE", "Clock": "clk", "Data": "mdata"})
        c.const(0, 1, "sec"); c.const(0, 1, "ded")
    else:
      u = c.putsub(eram, label="U_ECC_RAM")
      c.wire_up(u, {"clk": "clk", "ADDR": "ylo10", "WDATA": "rd2", "WE": "ramWE", "FLIP1": "MEM_FLIP1",
                  "FLIP2": "MEM_FLIP2", "PROT_OFF": "PROT_OFF", "RDATA": "mdata", "SEC": "sec", "DED": "ded"})
    c.and_(["ramRD", "ded", "run"], "dedEv")
    c.and_(["ramRD", "sec", "run"], "secEv")
    # --- column: write-back, halt, counters, IO
    c.col()
    c.mux(["mdata", "IO_RDATA"], "isIO", "loadData", 16)
    c.mux(["Y", "loadData", "npc", "zero16"], "WBSEL", "wb", 16)
    c.not_("dedEv", "noDed")
    c.and_(["REGWE", "run", "noDed"], "regWE")
    c.or_(["halted", "HALT", "dedEv"], "haltD")
    c.reg("haltD", "halted", "clk", 1, label="HALT_FF")
    c.not_("halted", "run")
    c.or_(["dedLatched", "dedEv"], "dedD")
    c.reg("dedD", "dedLatched", "clk", 1, label="ECC_FATAL_FF")
    c.and_(["MEMWR", "isIO", "run"], "ioWE")
    c.and_(["MEMRD", "isIO", "run"], "ioRE")
    c.not_("PROT_OFF", "protOn")
    c.and_(["mism", "run", "protOn"], "mismEv")
    c.col()
    for nm, en in (("TMR_MASKED", "mismEv"), ("ECC_CORRECTED", "secEv"), ("CYCLES", "run")):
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
    for nm, w, net in outs:
        c.pin_out(nm, w, net=net)

    # ---------------------------------------------------------------------------------------------
    # main : compact top-left Demo Panel (y < 850) + internal CPU/ROM/MMIO glue below (y >= 920)
    P.probe_sub(cpu, BUILD)
    mn = P.add(Circuit("main"), main=True)
    c = mn
    c.text(640, 30, "SiliconShield-X : fault-tolerant 16-bit RISC computer  (Simulate > Ticks Enabled, Ctrl+R = reset)", 18)

    # ===== INTERNAL ARCHITECTURE (placed below Demo Panel, y >= 920; wired first so Probe nets know widths) =====
    c.text(640, 890, "INTERNAL ARCHITECTURE  (Fault Logic, Instruction ROM, CPU, MMIO Decode)", 14)
    c.at(120, 940)
    # SEU one-shot + default fault mask
    c.reg("SEU_A", "seuPrev", "clk", 1, label="SEU_EDGE")
    c.not_("seuPrev", "nSeuPrev")
    c.and_(["SEU_A", "nSeuPrev"], "seuPulse")
    c.or_(["FAULT_A", "seuPulse"], "faultA")
    c.const(0, 16, "zero16")
    c.cmp_eq("FAULT_MASK", "zero16", "maskIsZero", 16)
    c.const(isa.DEFAULT_ALU_FAULT_MASK, 16, "defMask")
    c.mux(["FAULT_MASK", "defMask"], "maskIsZero", "mask", 16)
    # instruction ROM
    c.col(280)
    rom = c.put("Memory", "ROM", addrWidth=12, dataWidth=16, label="INSTRUCTION_ROM", labelvisible="true",
                contents=rom_contents(12, 16, program_words))
    c.wire_up(rom, {"Address": "pc12", "Data": "INSTR"})
    c.splitg("PC", 16, [(0, 11, "pc12"), (12, 15, None)])
    # CPU core
    c.col(280)
    u = c.putsub(cpu, label="U_CPU")
    c.wire_up(u, {"clk": "clk", "INSTR": "INSTR", "IO_RDATA": "ioRdata", "PROT_OFF": "PROT_OFF",
                  "FAULT_A": "faultA", "FAULT_B": "FAULT_B", "FAULT_MASK": "mask", "MEM_FLIP1": "MEM_FLIP1",
                  "MEM_FLIP2": "MEM_FLIP2", **{nm: nm for nm, w, net in outs}})
    # MMIO decode
    c.col(280)
    c.text(c.cx + 80, c.cy - 20, "MMIO DECODE (FF00..FF03)", 12)
    for k, nm in enumerate(("selPix", "selKey", "selScore", "selTty")):
        c.const(k, 8, f"a{k}")
        c.cmp_eq("IO_ADDR", f"a{k}", nm, 8)
    c.and_(["IO_WE", "selPix"], "pixWE")
    c.and_(["IO_RE", "selKey"], "keyRE")
    c.and_(["IO_WE", "selScore"], "scoreWE")
    c.and_(["IO_WE", "selTty"], "ttyWE")
    c.const(0, 1, "zero1")
    # Keyboard read mux + pixel RGB expander
    c.col(280)
    b = c.put("Wiring", "Bit Extender", in_width=7, out_width=16, type="zero"); c.wire_up(b, {1: "keyData", 0: "key16"})
    c.mux(["zero16", "key16"], "keyAvail", "keyVal", 16)
    c.mux(["zero16", "keyVal"], "selKey", "ioRdata", 16)
    c.splitg("IO_WDATA", 16, [(0, 4, "px"), (5, 9, "py"), (10, 11, "cB"), (12, 13, "cG"), (14, 15, "cR")])
    c.split("cR", 2, ["r0", "r1"]); c.split("cG", 2, ["g0", "g1"]); c.split("cB", 2, ["b0", "b1"])
    bits24 = []
    for ch in ("b", "g", "r"):
        bits24 += [f"{ch}{i % 2}" for i in range(8)]
    c.split("rgb24", 24, bits24)
    # Score register, TTY char split, display boot reset (+ headless test pins if MAXCYC)
    c.col(280)
    c.reg("IO_WDATA", "score", "clk", 16, en="scoreWE", label="SCORE_REG")
    c.splitg("score", 16, [(0, 3, "sc0"), (4, 7, "sc1"), (8, 11, "sc2"), (12, 15, "sc3")])
    c.splitg("IO_WDATA", 16, [(0, 6, "ttyChar"), (7, 15, None)])
    c.const(1, 1, "one1")
    c.reg("one1", "booted", "clk", 1, label="BOOTED")
    c.not_("booted", "vidRst")
    if "MAXCYC" in overrides:   # test build: stop after N cycles and expose counters
        c.col(240)
        c.const(int(overrides["MAXCYC"]), 16, "maxcyc")
        cc = c.put("Arithmetic", "Comparator", width=16, mode="unsigned")
        c.wire_up(cc, {0: "CNT_CYC", 1: "maxcyc", 3: "cycEq"})
        c.or_(["HALTED", "cycEq"], "haltT")
        c.pin_out("halt", 1, net="haltT")
        for nm in ("CNT_CYC", "CNT_TMR", "CNT_ECC", "HALTED", "ECC_FATAL", "R1"):
            c.pin_out("T_" + nm, 16 if nm.startswith(("CNT", "R")) else 1, net=nm)

    # ===== TOP-LEFT DEMO PANEL (fits cleanly inside ~1300 x 840 px at 100% zoom) =================
    # --- Left column: Fault-injection switches, clock & keyboard
    c.text(210, 60, "FAULT INJECTION & CONTROLS", 14)
    sw = [("PROT_OFF", 1, 180, 100, "bypass TMR + ECC"),
          ("FAULT_A", 1, 180, 150, "corrupt ALU-A"),
          ("FAULT_B", 1, 180, 200, "corrupt ALU-B (2=defeat)"),
          ("SEU_A", 1, 180, 250, "0->1 single-cycle upset"),
          ("FAULT_MASK", 16, 240, 310, "0 = 0x0004"),
          ("MEM_FLIP1", 1, 180, 370, "1-bit RAM error (SEC)"),
          ("MEM_FLIP2", 1, 180, 420, "2-bit RAM error (DED)")]
    for nm, w, px, py, desc in sw:
        if nm in overrides and nm != "MAXCYC":
            c.const(int(overrides[nm]), w, nm, xy=(px, py))
        else:
            c.pin_in(nm, w, xy=(px, py))
        c.text(px + (130 if w == 1 else 120), py, desc, 11, bold=False)
    clk_comp = c.add("Wiring", "Clock", 180, 480, label="CLK")
    c.connect(clk_comp, 0, "clk")
    c.text(310, 480, "system clock (Ctrl+K)", 11, bold=False)

    kb_hint = "KEYBOARD (Poke tool: a / d)" if ui_mode == "bricks" else "KEYBOARD (Poke tool: w / s)"
    c.text(200, 560, kb_hint, 12)
    kb = c.add("IO", "Keyboard", 120, 610)
    c.wire_up(kb, {"Clock": "clk", "Read enable": "keyRE", "Clear": "zero1", "Available": "keyAvail",
                   "Data": "keyData"})

    # --- Center column: Status LEDs, counters & registers
    c.text(680, 60, "STATUS & TELEMETRY", 14)
    leds = [("HALTED", "#ff0000"), ("ECC_FATAL", "#ff0000"), ("MISMATCH", "#ffa000"), ("BAD_A", "#ffa000"),
            ("BAD_B", "#ffa000"), ("BAD_C", "#ffa000"), ("ECC_FIX", "#00c000")]
    for idx, (nm, col) in enumerate(leds):
        l = c.add("IO", "LED", 590, 100 + 40 * idx, color=col, label=nm, facing="west")
        c.connect(l, 0, nm)
    for idx, nm in enumerate(("PC", "INSTR", "CNT_CYC", "CNT_TMR", "CNT_ECC", "FLAGS")):
        c.probe(nm, nm, xy=(590, 400 + 50 * idx))
    if "MAXCYC" not in overrides:
        c.pin_out("halt", 1, net="HALTED", xy=(590, 710))

    c.text(810, 80, "REGISTERS", 12)
    for k in range(1, 8):
        c.probe(f"R{k}", f"R{k}", xy=(790, 110 + 50 * (k - 1)))

    # --- Right column: 32x32 RGB Display, Score & TTY
    vx, vy = 1020, 360
    c.text(1120, 70, "32 x 32 DISPLAY (FF00)", 14)
    v = c.add("IO", "RGB Video", vx, vy, width=32, height=32, scale=8, color="888 RGB (24 bit)", cursor="No Cursor")
    c.wire_up(v, {0: "vidRst", 1: "clk", 2: "pixWE", 3: "px", 4: "py", 5: "rgb24"})

    if ui_mode == "bricks":
        c.text(1040, 480, "SCORE (00-99)", 12)
        c.text(1120, 520, "|", 14)
        c.text(1200, 480, "LIVES", 12)
    else:
        c.text(1040, 480, "WHITE (YOU)", 12)
        c.text(1120, 520, "VS", 14)
        c.text(1200, 480, "BLUE (CPU)", 12)
    for hx, net, col in ((1010, "sc3", "#222222"), (1060, "sc2", "#222222"),
                         (1170, "sc1", "#0099cc"), (1220, "sc0", "#0099cc")):
        h = c.add("IO", "Hex Digit Display", hx, 550, color=col)
        c.connect(h, "Data", net)

    c.text(1120, 600, "TTY OUTPUT (FF03)", 14)
    t = c.add("IO", "TTY", 1020, 700, rows=6, cols=32)
    c.wire_up(t, {"Clock": "clk", "Write enable": "ttyWE", "Data": "ttyChar", "Clear": "zero1"})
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
