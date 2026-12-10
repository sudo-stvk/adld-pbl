; =====================================================================================
; SiliconShield-X self test
; Runs every instruction type, prints "<letter><result-hex><. or X>" for each test on
; the TTY and finishes with PASS or FAIL.  Data RAM is used for the hex-digit table,
; so memory faults are visible too.
;   r6 = I/O base (0xFF00)   r7 = return address   r5 = saved return address
; =====================================================================================
.equ IO, 0xFF00
.equ TTY, 3
.equ FAILS, 16          ; RAM word holding the failure counter

start:
        LI   r6, IO
        ; ---- build hex-digit table in RAM[0..15] (exercises SW) --------------------
        CLR  r1
        LI   r4, '0'
tab1:   SW   r4, 0(r1)
        INC  r1
        INC  r4
        CMPI r1, 10
        BNE  tab1
        LI   r4, 'a'
tab2:   SW   r4, 0(r1)
        INC  r1
        INC  r4
        CMPI r1, 16
        BNE  tab2
        SW   r0, FAILS(r0)

        ; ---- A: ADD ------------------------------------------------------------------
        LI   r1, 0x1234
        LI   r2, 0x4321
        ADD  r1, r1, r2
        LI   r2, 0x5555
        LI   r3, 'A'
        CALL check
        ; ---- B: SUB
        LI   r1, 0x5555
        LI   r2, 0x1234
        SUB  r1, r1, r2
        LI   r2, 0x4321
        LI   r3, 'B'
        CALL check
        ; ---- C: AND   D: OR   E: XOR
        LI   r1, 0xF0F0
        LI   r2, 0x3C3C
        AND  r1, r1, r2
        LI   r2, 0x3030
        LI   r3, 'C'
        CALL check
        LI   r1, 0xF0F0
        LI   r2, 0x3C3C
        OR   r1, r1, r2
        LI   r2, 0xFCFC
        LI   r3, 'D'
        CALL check
        LI   r1, 0xF0F0
        LI   r2, 0x3C3C
        XOR  r1, r1, r2
        LI   r2, 0xCCCC
        LI   r3, 'E'
        CALL check
        ; ---- F: SLL  G: SRL  H: SRA (register shift amount)
        LI   r1, 1
        LI   r2, 15
        SLL  r1, r1, r2
        LI   r2, 0x8000
        LI   r3, 'F'
        CALL check
        LI   r1, 0x8000
        LI   r2, 4
        SRL  r1, r1, r2
        LI   r2, 0x0800
        LI   r3, 'G'
        CALL check
        LI   r1, 0x8000
        LI   r2, 4
        SRA  r1, r1, r2
        LI   r2, 0xF800
        LI   r3, 'H'
        CALL check
        ; ---- I: ADDI with negative immediate
        LI   r1, 100
        ADDI r1, r1, -30
        LI   r2, 70
        LI   r3, 'I'
        CALL check
        ; ---- J: ANDI   K: SLLI   L: SRLI   M: SRAI
        LI   r1, 0xABCD
        ANDI r1, r1, 15
        LI   r2, 0x000D
        LI   r3, 'J'
        CALL check
        LI   r1, 3
        SLLI r1, r1, 4
        LI   r2, 0x0030
        LI   r3, 'K'
        CALL check
        LI   r1, 0xF000
        SRLI r1, r1, 12
        LI   r2, 0x000F
        LI   r3, 'L'
        CALL check
        LI   r1, 0xF000
        SRAI r1, r1, 12
        LI   r2, 0xFFFF
        LI   r3, 'M'
        CALL check
        ; ---- N: LUI + ORI (16-bit constant construction)
        LUI  r1, 0xBE
        ORI  r1, 0xEF
        LI   r2, 0xBEEF
        LI   r3, 'N'
        CALL check
        BR   test_o             ; jump over mid-program subroutines (also exercises BR)

; ---------------------------------------------------------------------------------------
sub_q:  LI   r1, 0x0051
        RET

; check: print r3 (letter), r1 in hex, then '.' if r1 == r2 else 'X' (and count failure)
check:  MOV  r5, r7
        SW   r3, TTY(r6)
        CALL puthex
        CMP  r1, r2
        BEQ  ck_ok
        LW   r4, FAILS(r0)
        INC  r4
        SW   r4, FAILS(r0)
        LI   r4, 'X'
        J    ck_out
ck_ok:  LI   r4, '.'
ck_out: SW   r4, TTY(r6)
        LI   r4, ' '
        SW   r4, TTY(r6)
        JR   r5

; puthex: print r1 as 4 hex digits (uses r3, r4; table in RAM[0..15])
puthex: ADDI r3, r0, 12
ph_l:   SRL  r4, r1, r3
        ANDI r4, r4, 15
        LW   r4, 0(r4)
        SW   r4, TTY(r6)
        ADDI r3, r3, -4
        BGE  ph_l
        RET

        ; ---- O: store / load through the SECDED memory
test_o: LI   r4, 0x0200
        LI   r1, 0xCAFE
        SW   r1, 5(r4)
        CLR  r1
        LW   r1, 5(r4)
        LI   r2, 0xCAFE
        LI   r3, 'O'
        CALL check
        ; ---- P: conditional branches -> one bit per correct decision (expect 0x007F)
        CLR  r1
        LI   r2, -5
        LI   r4, 3
        CMP  r2, r2
        BNE  p1
        ORI  r1, 0x01           ; BEQ-path (not taken BNE)
p1:     CMP  r2, r4
        BEQ  p2
        ORI  r1, 0x02
p2:     CMP  r2, r4             ; -5 < 3 signed
        BGE  p3
        ORI  r1, 0x04
p3:     CMP  r4, r2             ; 3 >= -5 signed
        BLT  p4
        ORI  r1, 0x08
p4:     CMP  r4, r2             ; 3 > -5
        BGT  p5
        J    p6
p5:     ORI  r1, 0x10
p6:     CMP  r4, r2             ; 3 <u 0xFFFB
        BLTU p7
        J    p8
p7:     ORI  r1, 0x20
p8:     CMP  r2, r4             ; 0xFFFB >=u 3
        BGEU p9
        J    p10
p9:     ORI  r1, 0x40
p10:    LI   r2, 0x007F
        LI   r3, 'P'
        CALL check
        ; ---- Q: JAL / JR (subroutine returns 0x0051 and link register is correct)
        CALL sub_q
        LI   r2, 0x0051
        LI   r3, 'Q'
        CALL check
        ; ---- R: loop, sum 1..10 = 55
        CLR  r1
        LI   r4, 10
r_loop: ADD  r1, r1, r4
        DEC  r4
        BNE  r_loop
        LI   r2, 55
        LI   r3, 'R'
        CALL check
        ; ---- S: overflow flag 0x7FFF + 1 -> N=1 V=1 so signed ">= 0" (N xor V = 0)
        CLR  r1
        LI   r2, 0x7FFF
        ADDI r2, r2, 1
        BLT  s1
        INC  r1
s1:     LI   r2, 1
        LI   r3, 'S'
        CALL check
        ; ---- T: memory sweep: RAM[0x300+i] = 3*i, then sum back (expect 360 = 0x168)
        LI   r4, 0x0300
        CLR  r1
        CLR  r2
t1:     SW   r2, 0(r4)
        ADDI r2, r2, 3
        INC  r4
        INC  r1
        CMPI r1, 16
        BNE  t1
        LI   r4, 0x0300
        CLR  r1
        CLR  r3
t2:     LW   r2, 0(r4)
        ADD  r1, r1, r2
        INC  r4
        INC  r3
        CMPI r3, 16
        BNE  t2
        LI   r2, 0x0168
        LI   r3, 'T'
        CALL check
        ; ---- U: BR (op=6 cond=0), BLT taken, BGT equal (not taken), CMPI rs,0 unsigned
        CLR  r1
        BR   u1
        ORI  r1, 0x80           ; skipped by BR
u1:     ORI  r1, 0x01
        LI   r2, -5
        LI   r4, 3
        CMP  r2, r4             ; -5 < 3 -> BLT taken
        BLT  u2
        J    u3
u2:     ORI  r1, 0x02
u3:     CMP  r4, r4             ; 3 == 3 -> BGT must NOT be taken (!Z check)
        BGT  u4
        ORI  r1, 0x04
u4:     CMPI r4, 0              ; 3 >=u 0 -> C=1, BGEU taken
        BGEU u5
        J    u6
u5:     ORI  r1, 0x08
u6:     CMPI r4, 0              ; 3 <u 0 -> C=1, BLTU must NOT be taken
        BLTU u7
        ORI  r1, 0x10
u7:     LI   r2, 0x001F
        LI   r3, 'U'
        CALL check

        ; ---- verdict ----------------------------------------------------------------
        LI   r4, 10
        SW   r4, TTY(r6)
        LW   r4, FAILS(r0)
        CMP  r4, r0
        BNE  failed
        LI   r4, 'P'
        SW   r4, TTY(r6)
        LI   r4, 'A'
        SW   r4, TTY(r6)
        LI   r4, 'S'
        SW   r4, TTY(r6)
        SW   r4, TTY(r6)
        LI   r1, 0x600D
        SW   r1, 2(r6)          ; score display shows 600D
        HALT
failed: LI   r4, 'F'
        SW   r4, TTY(r6)
        LI   r4, 'A'
        SW   r4, TTY(r6)
        LI   r4, 'I'
        SW   r4, TTY(r6)
        LI   r4, 'L'
        SW   r4, TTY(r6)
        LW   r1, FAILS(r0)
        SW   r1, 2(r6)          ; score display shows number of failed tests
        HALT
