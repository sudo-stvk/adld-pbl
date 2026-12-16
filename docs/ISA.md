# SiliconShield-X instruction set

16-bit single-cycle Harvard RISC: 4K × 16 instruction ROM and 1K × 16 data RAM (stored as 22-bit SECDED words).
There are eight 16-bit registers. **r0 always reads 0** (writes to it are ignored), so `ADD r1, r2, r0` copies a register.
By convention r7 holds return addresses (`CALL`/`RET`) and r6 holds the I/O base 0xFF00.

## Instruction formats

```
 15   12 11    9 8     6 5     3 2     0
+-------+-------+-------+-------+-------+
|  op   |  rd   |  rs   |  rt   |  fn   |   R-type   (op = 0)
|  op   |  rd   |  rs   |     imm6      |   I-type   (imm6 signed -32..31)
|  op   |  rd   | - |      imm8         |   LUI / ORI (imm8 unsigned)
|  op   | cond/rd |        off9         |   B / JAL  (off9 signed, relative to PC+1)
+-------+-------+-------+-------+-------+
```

## Instructions

| op | mnemonic | operation | flags |
|---|---|---|---|
| 0 | `ADD SUB AND OR XOR SLL SRL SRA rd, rs, rt` (fn 0..7) | rd = rs ∘ rt (shift amount = rt[3:0]) | ZNCV |
| 1 | `ADDI rd, rs, imm6` | rd = rs + sext(imm6) | ZNCV |
| 2 | `LUI rd, imm8` | rd = imm8 << 8 | – |
| 3 | `ORI rd, imm8` | rd = rd \| imm8 | – |
| 4 | `LW rd, off(rs)` | rd = MEM[rs + off] | – |
| 5 | `SW rd, off(rs)` | MEM[rs + off] = rd | – |
| 6 | `BR BEQ BNE BLT BGE BGT BLTU BGEU label` | if cond: PC = PC + 1 + off9 | – |
| 7 | `JAL rd, label` | rd = PC + 1; PC = PC + 1 + off9 | – |
| 8 | `JR rs` | PC = rs | – |
| 9 / A / B | `SLLI / SRLI / SRAI rd, rs, n` | shift by n (0..15) | ZNCV |
| C | `ANDI rd, rs, imm6` | rd = rs & sext(imm6) | ZNCV |
| D | `RETI` | PC = EPC; FLAGS = EFLAGS; IE = 1 (return from timer IRQ) | ZNCV |
| E | reserved | NOP | – |
| F | `HALT` | stop the clock-enabled state (PC, registers, memory) | – |

Branch conditions (field 11..9): 0 always, 1 Z, 2 !Z, 3 N⊕V (signed <), 4 !(N⊕V) (signed ≥),
5 !Z ∧ !(N⊕V) (signed >), 6 !C (unsigned <), 7 C (unsigned ≥).
After SUB/CMP, C = 1 means "no borrow" (rs ≥ rt unsigned).

### Pseudo-instructions (assembler)

`NOP`, `MOV rd, rs`, `CLR rd`, `INC rd`, `DEC rd`, `NEG rd, rs`, `CMP rs, rt` (= SUB r0, rs, rt),
`CMPI rs, k` (= ADDI r0, rs, −k; or SUB r0, rs, r0 when k = 0), `LI rd, imm16` (= LUI + ORI, always 2 words),
`J label`, `CALL label` (= JAL r7), `RET` (= JR r7).
Directives: `.equ NAME value`, `.org addr`, `.word v, ...`. Character literals: `'a'`.

**Full 16-bit constants**: `LUI rd, hi8` followed by `ORI rd, lo8` (the `LI` pseudo-instruction).

## Memory map (data side)

| address | device | behaviour |
|---|---|---|
| 0x0000 – 0x03FF | ECC data RAM | 1024 words, mirrored up to 0xFEFF (only address bits 9..0 are used) |
| 0xFF00 | pixel (write, legacy) | 32×32 packed write to tile (0,0): X = bits 4..0, Y = bits 9..5, colour = bits 15..10 (RRGGBB) |
| 0xFF01 | keyboard (read) | returns the ASCII code of the oldest key, or 0 if none. **Reading consumes the key.** |
| 0xFF02 | score (write) | value shown on the 4 hex digits (left pair = bits 15..8, right pair = bits 7..0) |
| 0xFF03 | TTY (write) | bits 6..0 are printed as an ASCII character (used by the self-test & status) |
| 0xFF04 | `VID_X` (write) | 7-bit X coordinate (`0..127`) for the 4×4 tiled 128×128 RGB Video display wall |
| 0xFF05 | `VID_Y` (write) | 7-bit Y coordinate (`0..127`) for the 4×4 tiled 128×128 RGB Video display wall |
| 0xFF06 | `VID_PLOT` (write) | writes 6-bit RRGGBB colour (`bits 5..0`) to pixel `(VID_X, VID_Y)` and auto-increments `VID_X` (`+1 mod 128`) |
| 0xFF07 | `VID_RST` (write) | 1-cycle clear strobe: clears all 16,384 pixels across all 16 RGB Video tiles |
| 0xFF08 | `LFSR` (read) | 16-bit Galois LFSR (`taps 16, 14, 13, 11`, poly `0xB400`, reset seed `0xACE1`) |
| 0xFF09 | `TIMER_PERIOD` (write) | programmable frame timer period (`0` = disabled; `N > 0` fires IRQ every `N` cycles) |
| 0xFF0A | `TIMER_CTRL` (R/W) | write: `bit 0` = `TIMER_IE`, `bit 1 = 1` acks `IRQ_PENDING`; read: `{IRQ_PENDING, TIMER_IE}` |
| 0xFF0B | `CHKPT_SAVE` (write) | snapshots `R1..R7`, `FLAGS`, and `PC+1` into shadow bank; enables atomic 1-cycle `DED` rollback (`CNT_ROLLBACK`) |

Interrupt vector: when `IRQ_PENDING & TIMER_IE & IE`, CPU saves `PC → EPC`, `FLAGS → EFLAGS`, masks `IE = 0`, and jumps to **`0x0002`**. `RETI` (`0xD000`) restores `PC`, `FLAGS`, and `IE = 1`.

The I/O space is selected when address bits 15..8 = 0xFF. Reading any other I/O address returns 0.

## Control word (CONTROL_ROM, 128 × 19, address = op:fn)

| bits | signal | meaning |
|---|---|---|
| 2..0 | ALUOP | 0 ADD 1 SUB 2 AND 3 OR 4 XOR 5 SLL 6 SRL 7 SRA |
| 3 | ALUSRC | B operand = immediate |
| 5..4 | IMMSEL | 0 sext(imm6), 1 zext(imm8), 2 imm8<<8, 3 sext(off9) |
| 6 | AZERO | A operand = 0 (LUI) |
| 7 | RS1SEL | read port 1 uses the rd field (ORI) |
| 8 | RS2SEL | read port 2 uses the rd field (SW) |
| 9 | REGWE | write back to rd |
| 11..10 | WBSEL | 0 ALU, 1 memory/I-O load, 2 PC+1 |
| 12 / 13 | MEMRD / MEMWR | data memory access |
| 14 | FLAGWE | update ZNCV |
| 15 / 16 / 17 | BRANCH / JUMP / JR | next-PC selection |
| 18 | HALT | stop |
