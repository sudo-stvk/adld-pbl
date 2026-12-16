#!/usr/bin/env python3
"""
SiliconShield-X reference emulator: a cycle-accurate model of the Logisim circuit, including
TMR voting, SECDED memory, DED shadow-register rollback, 128x128 tiled video, 16-bit Galois
LFSR, programmable timer IRQ/RETI, and the same fault-injection switches.

usage: python cpu_emulator.py prog.hex [--max N] [--prot-off] [--fault-a] [--fault-b]
                              [--mask 0x0004] [--flip1] [--flip2] [--seu-ded] [--keys "wss"] [--trace]
"""
import argparse, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isa

M16 = 0xFFFF


def sext(v, bits):
    v &= (1 << bits) - 1
    return v - (1 << bits) if v >> (bits - 1) else v


def alu(a, b, op):
    """returns (y, c, v) exactly like ALU16.circ"""
    is_sub = op == 1
    is_arith = op in (0, 1)
    bx = (~b & M16) if is_sub else b
    full = a + bx + (1 if is_sub else 0)
    s = full & M16
    cout = full >> 16
    sh = b & 0xF
    y = {0: s, 1: s, 2: a & b, 3: a | b, 4: a ^ b, 5: (a << sh) & M16, 6: a >> sh,
         7: (sext(a, 16) >> sh) & M16}[op]
    a15, b15, s15 = a >> 15, bx >> 15, s >> 15
    v = int(a15 == b15 and s15 != a15) & is_arith
    c = cout & is_arith
    return y, c, v


class CPU:
    def __init__(self, program, prot_off=False, fault_a=False, fault_b=False, mask=0, flip1=False, flip2=False,
                 keys="", seu_ded=False):
        self.rom = list(program) + [0] * (isa.ROM_WORDS - len(program))
        self.ram = [0] * isa.RAM_WORDS          # stores 22-bit codewords
        self.r = [0] * 8
        self.pc = 0
        self.flags = 0                          # bit0 Z, bit1 N, bit2 C, bit3 V
        self.halted = False
        self.ecc_fatal = False
        self.prot_off, self.fault_a, self.fault_b = prot_off, fault_a, fault_b
        self.mask = mask if mask else isa.DEFAULT_ALU_FAULT_MASK
        self.flip1, self.flip2 = flip1, flip2
        self.seu_ded_pending = bool(seu_ded)    # one-shot 2-bit RAM upset consumed on next RAM read
        self.keys = list(keys)
        self.tty = ""
        self.score = 0
        self.fb = {}                             # (x,y) -> rgb6 (0..127 x 0..127)
        self.vid_x = 0                           # 7-bit MMIO X (0..127)
        self.vid_y = 0                           # 7-bit MMIO Y (0..127)
        self.pixel_writes = 0
        # 16-bit Galois LFSR (taps 16,14,13,11 -> 0xB400, non-zero seed 0xACE1)
        self.lfsr = isa.LFSR_SEED
        # Programmable timer + IRQ/RETI state
        self.timer_period = 0
        self.timer_cnt = 0
        self.timer_ie = False
        self.irq_pending = False
        self.ie = True                           # global IE (unmasked on reset; timer_ie starts False)
        self.epc = 0
        self.eflags = 0
        # DED shadow-register checkpoint & rollback state
        self.chkpt_valid = False
        self.sh_r = [0] * 8
        self.sh_pc = 0
        self.sh_flags = 0
        self.cnt_tmr = self.cnt_ecc = self.cnt_rollback = self.cycles = 0
        self.seu_cycles = set()                  # cycles with a one-shot fault on ALU-A
        self.alu_fault_hook = None               # f(cycle) -> (maskA, maskB, maskC) for experiments

    def inject_seu_ded(self):
        """Arm a single-shot 2-bit RAM error for the next RAM read (mirrors SEU_DED 0->1)."""
        self.seu_ded_pending = True

    # ------------------------------------------------------------------------------------------
    def tmr(self, a, b, op):
        outs = [alu(a, b, op) for _ in range(3)]
        ma = self.mask if (self.fault_a or self.cycles in self.seu_cycles) else 0
        mb = self.mask if self.fault_b else 0
        mc = 0
        if self.alu_fault_hook:
            ha, hb, hc = self.alu_fault_hook(self.cycles)
            ma ^= ha; mb ^= hb; mc ^= hc
        packed = []
        for (y, c, v), m in zip(outs, (ma, mb, mc)):
            packed.append(((y ^ m) & M16) | (c << 16) | (v << 17))
        pa, pb, pc = packed
        pv = (pa & pb) | (pb & pc) | (pc & pa)
        mism = not (pa == pv and pb == pv and pc == pv)
        p = pa if self.prot_off else pv
        return p & M16, (p >> 16) & 1, (p >> 17) & 1, mism

    def _advance_lfsr(self):
        lsb = self.lfsr & 1
        self.lfsr = ((self.lfsr >> 1) ^ (isa.LFSR_POLY if lsb else 0)) & M16

    def step(self):
        if self.halted:
            return False
        fb = self.flags                          # branch uses flags from previous instructions
        ins = self.rom[self.pc & 0xFFF]
        op, rd, rs, rt, fn = ins >> 12, (ins >> 9) & 7, (ins >> 6) & 7, (ins >> 3) & 7, ins & 7
        is_reti = (op == isa.OPS["RETI"])
        c = isa.control(op, fn)
        imm = [sext(ins, 6) & M16, ins & 0xFF, (ins & 0xFF) << 8, sext(ins, 9) & M16][c["IMMSEL"]]
        ra1 = rd if c["RS1SEL"] else rs
        ra2 = rd if c["RS2SEL"] else rt
        rd1, rd2 = self.r[ra1], self.r[ra2]
        a = 0 if c["AZERO"] else rd1
        b = imm if c["ALUSRC"] else rd2
        y, fc, fv, mism = self.tmr(a, b, c["ALUOP"])
        npc = (self.pc + 1) & M16

        # Interrupt check (evaluated before committing current instruction)
        irq_active = self.irq_pending and self.timer_ie
        take_irq = irq_active and self.ie and not c["HALT"]

        # Memory / MMIO
        is_io = (y >> 8) == 0xFF
        lo8 = y & 0xFF
        load = 0
        sec_ev = ded_ev = False
        ram_rd = bool(c["MEMRD"] and not is_io and not take_irq)
        if ram_rd:
            cw = self.ram[y & 0x3FF]
            eff_flip2 = self.flip2 or self.seu_ded_pending
            fm = (isa.MEM_FLIP1_MASK if (self.flip1 or eff_flip2) else 0) | (
                isa.MEM_FLIP2_MASK if eff_flip2 else 0)
            fixed, raw, sec, ded = isa.ecc_decode(cw ^ fm)
            if self.prot_off:
                load = raw
            else:
                load = fixed
                sec_ev, ded_ev = bool(sec), bool(ded)
            # Consume one-shot SEU_DED on this RAM read
            if self.seu_ded_pending:
                self.seu_ded_pending = False
        elif c["MEMRD"] and is_io and not take_irq:
            if lo8 == 0x01:
                load = ord(self.keys.pop(0)) & 0x7F if self.keys else 0
            elif lo8 == 0x08:
                load = self.lfsr
            elif lo8 == 0x0A:
                load = (int(self.irq_pending) << 1) | int(self.timer_ie)

        rb_trig = bool(ded_ev and self.chkpt_valid)
        ded_fatal_ev = bool(ded_ev and not self.chkpt_valid)

        # Timer tick (runs every active cycle, synced to rising clock edge)
        t_fire = False
        next_timer_cnt = self.timer_cnt
        next_timer_period = self.timer_period
        next_timer_ie = self.timer_ie
        irq_ack = False
        if self.timer_period != 0:
            if ((self.timer_cnt + 1) & M16) == self.timer_period:
                t_fire = True
                next_timer_cnt = 0
            else:
                next_timer_cnt = (self.timer_cnt + 1) & M16

        # Writes (suppressed on take_irq or rb_trig)
        chkpt_save = False
        if c["MEMWR"] and not take_irq and not rb_trig:
            if is_io:
                if lo8 == 0x00:
                    self.fb[(rd2 & 31, (rd2 >> 5) & 31)] = (rd2 >> 10) & 0x3F
                    self.pixel_writes += 1
                elif lo8 == 0x02:
                    self.score = rd2
                elif lo8 == 0x03:
                    self.tty += chr(rd2 & 0x7F)
                elif lo8 == 0x04:
                    self.vid_x = rd2 & 0x7F
                elif lo8 == 0x05:
                    self.vid_y = rd2 & 0x7F
                elif lo8 == 0x06:
                    self.fb[(self.vid_x, self.vid_y)] = rd2 & 0x3F
                    self.vid_x = (self.vid_x + 1) & 0x7F
                    self.pixel_writes += 1
                elif lo8 == 0x07:
                    self.fb.clear()
                elif lo8 == 0x09:
                    next_timer_period = rd2
                    next_timer_cnt = 0
                elif lo8 == 0x0A:
                    next_timer_ie = bool(rd2 & 1)
                    if rd2 & 2:
                        irq_ack = True
                elif lo8 == 0x0B:
                    chkpt_save = True
            else:
                self.ram[y & 0x3FF] = isa.ecc_encode(rd2)

        # Checkpoint save snapshots current R1..R7, FLAGS, and npc (PC+1)
        if chkpt_save:
            self.sh_r = list(self.r)
            self.sh_flags = self.flags
            self.sh_pc = npc
            self.chkpt_valid = True

        # Architectural state updates (rising clock edge)
        if rb_trig:
            # Atomic 1-cycle DED rollback to checkpoint
            self.r = list(self.sh_r)
            self.r[0] = 0
            self.flags = self.sh_flags
            self.pc = self.sh_pc
            self.cnt_rollback += 1
        elif take_irq:
            self.epc = self.pc
            self.eflags = self.flags
            self.ie = False
            self.pc = isa.IRQ_VECTOR
        else:
            wb = [y, load, npc, 0][c["WBSEL"]]
            if c["REGWE"] and not ded_ev and rd != 0:
                self.r[rd] = wb & M16
            if is_reti:
                self.flags = self.eflags
                self.ie = True
                self.pc = self.epc
            else:
                if c["FLAGWE"]:
                    z, n = int(y == 0), y >> 15
                    self.flags = z | (n << 1) | (fc << 2) | (fv << 3)
                # next pc (uses OLD flags, as the hardware does)
                Z, N, C, V = fb & 1, (fb >> 1) & 1, (fb >> 2) & 1, (fb >> 3) & 1
                lt = N ^ V
                cond = [1, Z, 1 - Z, lt, 1 - lt, (1 - Z) & (1 - lt), 1 - C, C][rd]
                taken = (c["BRANCH"] and cond) or c["JUMP"]
                nxt = (npc + sext(ins, 9)) & M16 if taken else npc
                if c["JR"]:
                    nxt = rd1
                self.pc = nxt

        # Commit peripheral clocks (LFSR, Timer)
        self._advance_lfsr()
        self.timer_period = next_timer_period
        self.timer_cnt = next_timer_cnt
        self.timer_ie = next_timer_ie
        self.irq_pending = (self.irq_pending and not irq_ack) or t_fire

        if mism and not self.prot_off:
            self.cnt_tmr += 1
        if sec_ev:
            self.cnt_ecc += 1
        self.cycles += 1
        if c["HALT"] or ded_fatal_ev:
            self.halted = True
        if ded_fatal_ev:
            self.ecc_fatal = True
        return True

    def run(self, max_cycles=1_000_000, trace=False):
        while not self.halted and self.cycles < max_cycles:
            if trace:
                print(f"{self.cycles:6d} pc={self.pc:04x} ins={self.rom[self.pc & 0xFFF]:04x} r={self.r}")
            self.step()
        return self


def load_hex(path):
    words = []
    for line in open(path):
        line = line.split("#")[0].strip()
        if not line or line.startswith("v"):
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("hex")
    ap.add_argument("--max", type=int, default=1_000_000)
    ap.add_argument("--prot-off", action="store_true")
    ap.add_argument("--fault-a", action="store_true")
    ap.add_argument("--fault-b", action="store_true")
    ap.add_argument("--mask", type=lambda s: int(s, 0), default=0)
    ap.add_argument("--flip1", action="store_true")
    ap.add_argument("--flip2", action="store_true")
    ap.add_argument("--seu-ded", action="store_true")
    ap.add_argument("--keys", default="")
    ap.add_argument("--trace", action="store_true")
    a = ap.parse_args()
    cpu = CPU(load_hex(a.hex), a.prot_off, a.fault_a, a.fault_b, a.mask, a.flip1, a.flip2, a.keys, a.seu_ded)
    cpu.run(a.max, a.trace)
    print(cpu.tty, end="" if cpu.tty.endswith("\n") else "\n")
    print(f"halted={cpu.halted} ecc_fatal={cpu.ecc_fatal} cycles={cpu.cycles} pc={cpu.pc:04x} "
          f"tmr_masked={cpu.cnt_tmr} ecc_corrected={cpu.cnt_ecc} rollbacks={cpu.cnt_rollback} score={cpu.score:04x}")
    print("regs:", " ".join(f"r{i}={v:04x}" for i, v in enumerate(cpu.r)))


if __name__ == "__main__":
    main()
