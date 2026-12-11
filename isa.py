"""
SiliconShield-X ISA  (single source of truth for assembler, emulator and control ROM)

16-bit instruction word
  15..12 op | 11..9 rd | 8..6 rs | 5..3 rt | 2..0 fn          (R-type)
  15..12 op | 11..9 rd | 8..6 rs | 5..0 imm6 (signed)         (I-type)
  15..12 op | 11..9 rd | 8 unused | 7..0 imm8 (unsigned)      (LUI / ORI)
  15..12 op | 11..9 cond/rd | 8..0 off9 (signed, PC-relative) (B / JAL)

r0 always reads as 0; writes to r0 are ignored.
Flags Z N C V are written by R-type ALU ops, ADDI, ANDI and shifts-immediate.
C after ADD = carry out; after SUB = NOT borrow (C=1 when rs >= rt unsigned).
"""

OPS = {
    "R": 0x0, "ADDI": 0x1, "LUI": 0x2, "ORI": 0x3, "LW": 0x4, "SW": 0x5, "B": 0x6,
    "JAL": 0x7, "JR": 0x8, "SLLI": 0x9, "SRLI": 0xA, "SRAI": 0xB, "ANDI": 0xC, "RETI": 0xD, "HALT": 0xF,
}
FUNCT = {"ADD": 0, "SUB": 1, "AND": 2, "OR": 3, "XOR": 4, "SLL": 5, "SRL": 6, "SRA": 7}
ALU = FUNCT  # ALU op encoding is the same as the R-type funct
COND = {"BR": 0, "BEQ": 1, "BNE": 2, "BLT": 3, "BGE": 4, "BGT": 5, "BLTU": 6, "BGEU": 7}

# Memory map
MMIO_PIXEL, MMIO_KEY, MMIO_SCORE, MMIO_TTY = 0xFF00, 0xFF01, 0xFF02, 0xFF03
MMIO_VID_X, MMIO_VID_Y, MMIO_VID_PLOT, MMIO_VID_RST = 0xFF04, 0xFF05, 0xFF06, 0xFF07
MMIO_LFSR, MMIO_TIMER_PERIOD, MMIO_TIMER_CTRL, MMIO_CHKPT_SAVE = 0xFF08, 0xFF09, 0xFF0A, 0xFF0B
IRQ_VECTOR = 0x0002
LFSR_SEED = 0xACE1      # non-zero reset seed for 16-bit Galois LFSR
LFSR_POLY = 0xB400      # taps 16, 14, 13, 11 (x^16 + x^14 + x^13 + x^11 + 1)
RAM_WORDS = 1024        # data RAM: 1K words x 22 bits (16 data + 6 SECDED)
ROM_WORDS = 4096        # instruction ROM: 4K x 16 (12-bit PC, >= 2048 words)

# ---- control word (control ROM output, 19 bits) ------------------------------------------------
CTRL_FIELDS = [  # name, lsb, width
    ("ALUOP", 0, 3), ("ALUSRC", 3, 1), ("IMMSEL", 4, 2), ("AZERO", 6, 1), ("RS1SEL", 7, 1),
    ("RS2SEL", 8, 1), ("REGWE", 9, 1), ("WBSEL", 10, 2), ("MEMRD", 12, 1), ("MEMWR", 13, 1),
    ("FLAGWE", 14, 1), ("BRANCH", 15, 1), ("JUMP", 16, 1), ("JR", 17, 1), ("HALT", 18, 1),
]
CTRL_WIDTH = 19
IMM6S, IMM8Z, IMM8HI, OFF9S = 0, 1, 2, 3
WB_ALU, WB_MEM, WB_PC1 = 0, 1, 2


def control(op, fn):
    """Return dict of control signals for opcode op and funct fn."""
    c = {name: 0 for name, _, _ in CTRL_FIELDS}
    if op == 0x0:
        c.update(ALUOP=fn, REGWE=1, FLAGWE=1)
    elif op == 0x1:
        c.update(ALUOP=ALU["ADD"], ALUSRC=1, IMMSEL=IMM6S, REGWE=1, FLAGWE=1)
    elif op == 0x2:
        c.update(ALUOP=ALU["OR"], ALUSRC=1, IMMSEL=IMM8HI, AZERO=1, REGWE=1)
    elif op == 0x3:
        c.update(ALUOP=ALU["OR"], ALUSRC=1, IMMSEL=IMM8Z, RS1SEL=1, REGWE=1)
    elif op == 0x4:
        c.update(ALUOP=ALU["ADD"], ALUSRC=1, IMMSEL=IMM6S, REGWE=1, WBSEL=WB_MEM, MEMRD=1)
    elif op == 0x5:
        c.update(ALUOP=ALU["ADD"], ALUSRC=1, IMMSEL=IMM6S, RS2SEL=1, MEMWR=1)
    elif op == 0x6:
        c.update(BRANCH=1)
    elif op == 0x7:
        c.update(JUMP=1, REGWE=1, WBSEL=WB_PC1)
    elif op == 0x8:
        c.update(JR=1)
    elif op in (0x9, 0xA, 0xB):
        c.update(ALUOP={0x9: ALU["SLL"], 0xA: ALU["SRL"], 0xB: ALU["SRA"]}[op], ALUSRC=1, IMMSEL=IMM6S,
                 REGWE=1, FLAGWE=1)
    elif op == 0xC:
        c.update(ALUOP=ALU["AND"], ALUSRC=1, IMMSEL=IMM6S, REGWE=1, FLAGWE=1)
    elif op == 0xF:
        c.update(HALT=1)
    # 0xD, 0xE: reserved -> behave as NOP
    return c


def control_word(op, fn):
    c = control(op, fn)
    w = 0
    for name, lsb, width in CTRL_FIELDS:
        w |= (c[name] & ((1 << width) - 1)) << lsb
    return w


def control_rom():
    """128 entries, address = op<<3 | fn"""
    return [control_word(a >> 3, a & 7) for a in range(128)]


# ---- SECDED(22,16) ------------------------------------------------------------------------------
# Codeword bit j (1..21) is Hamming position j; bit 0 is the overall parity bit.
DATA_POS = [3, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15, 17, 18, 19, 20, 21]
PARITY_POS = [1, 2, 4, 8, 16]


def ecc_encode(d):
    cw = 0
    for i, pos in enumerate(DATA_POS):
        if (d >> i) & 1:
            cw |= 1 << pos
    for k, ppos in enumerate(PARITY_POS):
        p = 0
        for pos in DATA_POS:
            if pos & (1 << k):
                p ^= (cw >> pos) & 1
        cw |= p << ppos
    overall = bin(cw).count("1") & 1
    return cw | overall


def ecc_decode(cw):
    """returns (corrected_data, raw_data, sec, ded)"""
    s = 0
    for k in range(5):
        p = 0
        for j in range(1, 22):
            if j & (1 << k):
                p ^= (cw >> j) & 1
        s |= p << k
    P = bin(cw & 0x3FFFFF).count("1") & 1
    fixed = cw
    if P and 1 <= s <= 21:
        fixed ^= 1 << s
    raw = sum(((cw >> pos) & 1) << i for i, pos in enumerate(DATA_POS))
    data = sum(((fixed >> pos) & 1) << i for i, pos in enumerate(DATA_POS))
    sec = P
    ded = int((not P) and s != 0)
    return data, raw, sec, ded


# fault injection constants (shared with the circuit)
MEM_FLIP1_MASK = 1 << 5                  # one bit of the stored codeword (data bit d1)
MEM_FLIP2_MASK = (1 << 5) | (1 << 12)    # two bits -> uncorrectable
DEFAULT_ALU_FAULT_MASK = 0x0004          # used when the FAULT_MASK pin is left at 0
