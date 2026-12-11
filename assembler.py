#!/usr/bin/env python3
"""
SiliconShield-X assembler.

usage: python assembler.py prog.asm [-o prog.hex]
   writes prog.hex (Logisim "v3.0 hex words addressed", loadable into the INSTRUCTION_ROM
   with right-click > Load Image...) and prog.lst (listing).

Syntax
  ; comment              label:               .equ NAME expr        .org expr      .word expr
  ADD SUB AND OR XOR SLL SRL SRA   rd, rs, rt
  ADDI ANDI SLLI SRLI SRAI         rd, rs, imm6         (imm6 signed -32..31; shifts 0..15)
  LUI rd, imm8   (rd = imm8 << 8)        ORI rd, imm8   (rd = rd | imm8)
  LW rd, off(rs)         SW rd, off(rs)         (off signed -32..31)
  BR BEQ BNE BLT BGE BGT BLTU BGEU label         (PC-relative, -256..255)
  JAL rd, label          JR rs           HALT
Pseudo-instructions
  NOP  MOV rd,rs  LI rd,imm16 (always 2 words)  CLR rd  INC rd  DEC rd  CMP rs,rt
  CMPI rs,imm (ADDI r0,rs,-imm)  J label  CALL label (JAL r7)  RET (JR r7)  NEG rd,rs
"""
import os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isa


class AsmError(Exception):
    pass


REG = {f"r{i}": i for i in range(8)}
REG.update({"zero": 0, "sp": 6, "ra": 7})


def size_of(mn):
    return 2 if mn == "LI" else 1


def parse_line(line):
    line = re.sub(r"'(.)'", lambda m: str(ord(m.group(1))), line)  # char literals (also ';')
    line = line.split(";")[0].strip()
    labels = []
    while True:
        m = re.match(r"^([A-Za-z_][\w]*)\s*:(.*)$", line)
        if not m:
            break
        labels.append(m.group(1))
        line = m.group(2).strip()
    if not line:
        return labels, None, []
    parts = line.split(None, 1)
    mn = parts[0].upper()
    args = []
    if len(parts) > 1:
        # split on commas not inside parentheses
        depth, cur = 0, ""
        for ch in parts[1]:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            if ch == "," and depth == 0:
                args.append(cur.strip()); cur = ""
            else:
                cur += ch
        if cur.strip():
            args.append(cur.strip())
    return labels, mn, args


class Assembler:
    def __init__(self):
        self.sym = {}

    def ev(self, expr, pc=None):
        e = re.sub(r"'(.)'", lambda m: str(ord(m.group(1))), expr.strip())
        try:
            return int(eval(e, {"__builtins__": {}}, dict(self.sym)))
        except Exception as ex:
            raise AsmError(f"bad expression {expr!r}: {ex}")

    def reg(self, s):
        s = s.strip().lower()
        if s not in REG:
            raise AsmError(f"bad register {s!r}")
        return REG[s]

    def mem(self, s):
        m = re.match(r"^(.*)\((\s*\w+\s*)\)$", s.strip())
        if not m:
            raise AsmError(f"expected off(reg), got {s!r}")
        off = self.ev(m.group(1)) if m.group(1).strip() else 0
        return off, self.reg(m.group(2))

    @staticmethod
    def chk(v, lo, hi, what):
        if not lo <= v <= hi:
            raise AsmError(f"{what} {v} out of range {lo}..{hi}")
        return v

    def encode(self, mn, a, pc):
        R = lambda op, rd, rs, rt, fn: (op << 12) | (rd << 9) | (rs << 6) | (rt << 3) | fn
        I6 = lambda op, rd, rs, imm: (op << 12) | (rd << 9) | (rs << 6) | (self.chk(imm, -32, 31, "imm6") & 0x3F)
        I8 = lambda op, rd, imm: (op << 12) | (rd << 9) | (self.chk(imm, 0, 255, "imm8") & 0xFF)
        rel = lambda target: self.chk(target - (pc + 1), -256, 255, "branch offset") & 0x1FF
        if mn in isa.FUNCT:
            return [R(0, self.reg(a[0]), self.reg(a[1]), self.reg(a[2]), isa.FUNCT[mn])]
        if mn in ("ADDI", "ANDI"):
            return [I6(isa.OPS[mn], self.reg(a[0]), self.reg(a[1]), self.ev(a[2]))]
        if mn in ("SLLI", "SRLI", "SRAI"):
            return [I6(isa.OPS[mn], self.reg(a[0]), self.reg(a[1]), self.chk(self.ev(a[2]), 0, 15, "shift"))]
        if mn == "LUI":
            return [I8(2, self.reg(a[0]), self.ev(a[1]))]
        if mn == "ORI":
            return [I8(3, self.reg(a[0]), self.ev(a[1]))]
        if mn in ("LW", "SW"):
            off, rs = self.mem(a[1])
            return [I6(isa.OPS[mn], self.reg(a[0]), rs, off)]
        if mn in isa.COND:
            return [(6 << 12) | (isa.COND[mn] << 9) | rel(self.ev(a[0]))]
        if mn == "JAL":
            return [(7 << 12) | (self.reg(a[0]) << 9) | rel(self.ev(a[1]))]
        if mn == "JR":
            return [(8 << 12) | (self.reg(a[0]) << 6)]
        if mn == "RETI":
            return [0xD000]
        if mn == "HALT":
            return [0xF000]
        # pseudo
        if mn == "NOP":
            return [0x0000]
        if mn == "MOV":
            return self.encode("ADD", [a[0], a[1], "r0"], pc)
        if mn == "CLR":
            return self.encode("ADD", [a[0], "r0", "r0"], pc)
        if mn == "NEG":
            return self.encode("SUB", [a[0], "r0", a[1]], pc)
        if mn == "INC":
            return self.encode("ADDI", [a[0], a[0], "1"], pc)
        if mn == "DEC":
            return self.encode("ADDI", [a[0], a[0], "-1"], pc)
        if mn == "CMP":
            return self.encode("SUB", ["r0", a[0], a[1]], pc)
        if mn == "CMPI":
            v = self.ev(a[1])
            if v == 0:
                return self.encode("SUB", ["r0", a[0], "r0"], pc)
            return [I6(1, 0, self.reg(a[0]), -v)]
        if mn == "LI":
            v = self.ev(a[1]) & 0xFFFF
            rd = self.reg(a[0])
            return [I8(2, rd, v >> 8), I8(3, rd, v & 0xFF)]
        if mn == "J":
            return self.encode("JAL", ["r0", a[0]], pc)
        if mn == "CALL":
            return self.encode("JAL", ["r7", a[0]], pc)
        if mn == "RET":
            return self.encode("JR", ["r7"], pc)
        raise AsmError(f"unknown instruction {mn}")

    def assemble(self, text):
        lines = text.splitlines()
        # pass 1: symbols
        pc = 0
        for n, line in enumerate(lines, 1):
            try:
                labels, mn, args = parse_line(line)
                for l in labels:
                    if l in self.sym:
                        raise AsmError(f"duplicate label {l}")
                    self.sym[l] = pc
                if mn is None:
                    continue
                if mn == ".EQU":
                    name, expr = args[0].split(None, 1) if len(args) == 1 else (args[0], args[1])
                    self.sym[name.strip()] = self.ev(expr)
                elif mn == ".ORG":
                    pc = self.ev(args[0])
                elif mn == ".WORD":
                    pc += len(args)
                else:
                    pc += size_of(mn)
            except AsmError as e:
                raise AsmError(f"line {n}: {e}\n    {line}")
        # pass 2
        mem = {}
        listing = []
        pc = 0
        for n, line in enumerate(lines, 1):
            try:
                labels, mn, args = parse_line(line)
                if mn is None or mn == ".EQU":
                    listing.append(f"{'':16}{line}")
                    continue
                if mn == ".ORG":
                    pc = self.ev(args[0])
                    listing.append(f"{'':16}{line}")
                    continue
                words = [self.ev(x) & 0xFFFF for x in args] if mn == ".WORD" else self.encode(mn, args, pc)
                for k, w in enumerate(words):
                    if pc + k in mem:
                        raise AsmError(f"address {pc + k:#x} used twice")
                    mem[pc + k] = w
                listing.append(f"{pc:04x}: {' '.join(f'{w:04x}' for w in words):9} {line}")
                pc += len(words)
            except AsmError as e:
                raise AsmError(f"line {n}: {e}\n    {line}")
        if mem and max(mem) >= isa.ROM_WORDS:
            raise AsmError("program does not fit into 4K ROM")
        size = (max(mem) + 1) if mem else 0
        words = [mem.get(i, 0) for i in range(size)]
        return words, "\n".join(listing)


def assemble_file(path):
    return Assembler().assemble(open(path, encoding="utf-8").read())


def write_hex(words, path):
    with open(path, "w") as f:
        f.write("v3.0 hex words addressed\n")
        for i in range(0, len(words), 8):
            f.write(f"{i:03x}: " + " ".join(f"{w:04x}" for w in words[i:i + 8]) + "\n")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    src = sys.argv[1]
    out = sys.argv[sys.argv.index("-o") + 1] if "-o" in sys.argv else os.path.splitext(src)[0] + ".hex"
    try:
        words, listing = assemble_file(src)
    except AsmError as e:
        print("error:", e)
        sys.exit(1)
    write_hex(words, out)
    open(os.path.splitext(out)[0] + ".lst", "w").write(listing + "\n")
    print(f"{src}: {len(words)} words -> {out}")


if __name__ == "__main__":
    main()
