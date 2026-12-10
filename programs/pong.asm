; =====================================================================================
; SiliconShield-X  PONG   (WHITE = left player paddle, BLUE/CYAN = right CPU paddle)
;   Select Poke (hand) tool, click the Keyboard box, then w/W = up, s/S = down
;   SCOREBOARD: WHITE (left 2 digits) vs BLUE (right 2 digits), decimal BCD 00..99
; Pure assembly firmware: uses only memory-mapped I/O (pixel FF00, key FF01, score FF02).
; =====================================================================================
.equ IO,     0xFF00
.equ KEY,    1
.equ SCORE,  2
.equ TTY,    3
; RAM variables (addresses 0..31 are reachable with off(r0))
.equ BX, 0
.equ BY, 1
.equ DX, 2
.equ DY, 3
.equ PY, 4          ; player paddle top (0..26)
.equ AY, 5          ; computer paddle top (0..26)
.equ PTS, 6         ; player points (2-digit BCD 0x00..0x99)
.equ AIP, 7         ; computer points (2-digit BCD 0x00..0x99)
.equ FRAME, 8
; colours, already shifted into bits 15..10 (RRGGBB); low byte is 0 so LUI loads them in 1 cycle
.equ WHITE_HI,  0xFC
.equ YELLOW_HI, 0xF0
.equ CYAN_HI,   0x3C

start:  LI   r6, IO
        LI   r1, 'P'
        SW   r1, TTY(r6)
        LI   r1, 'O'
        SW   r1, TTY(r6)
        LI   r1, 'N'
        SW   r1, TTY(r6)
        LI   r1, 'G'
        SW   r1, TTY(r6)
        LI   r1, ' '
        SW   r1, TTY(r6)
        LI   r1, 'w'
        SW   r1, TTY(r6)
        LI   r1, '/'
        SW   r1, TTY(r6)
        LI   r1, 's'
        SW   r1, TTY(r6)
        ADDI r1, r0, 13
        SW   r1, PY(r0)
        SW   r1, AY(r0)
        ADDI r1, r0, 1
        SW   r1, DY(r0)
        ADDI r3, r0, -1         ; first serve towards the player
        SW   r3, DX(r0)
        J    serve

; ------------------------------------------------------------------ main loop ----------
; Input is polled TWICE per ball step (before & after ball update) and drains the entire
; Keyboard FIFO each time (zero key-repeat queue lag!) moving the white paddle 2 px per
; input. Ball skips columns x=1 / x=30 on a miss, keeping ball & paddles pixel-disjoint.
loop:   CALL poll_in

        ; ---- ball update (disjoint from paddle columns x=1 and x=30)
        LW   r1, BX(r0)
        LW   r2, BY(r0)
        SLLI r4, r2, 5          ; erase ball (inline plot, colour 0)
        OR   r4, r4, r1
        SW   r4, 0(r6)
        LW   r3, DY(r0)
        ADD  r2, r2, r3         ; ny
        CMP  r2, r0
        BLT  vflip
        CMPI r2, 31
        BGT  vflip
        J    vok
vflip:  NEG  r3, r3             ; bounce off top / bottom wall
        SW   r3, DY(r0)
        LW   r2, BY(r0)
        ADD  r2, r2, r3
vok:    LW   r3, DX(r0)
        ADD  r1, r1, r3         ; nx
        CMPI r1, 1              ; reached the player's paddle column?
        BNE  chk_ai
        LW   r4, PY(r0)
        CMP  r2, r4
        BLT  pl_miss
        ADDI r4, r4, 5
        CMP  r2, r4
        BGT  pl_miss
        ADDI r3, r0, 1          ; hit -> bounce right
        SW   r3, DX(r0)
        LW   r1, BX(r0)
        INC  r1
        J    store
pl_miss: DEC r1                 ; missed -> enter goal gutter x=0 (never land on x=1)
        J    store
chk_ai: CMPI r1, 30             ; reached the computer's paddle column?
        BNE  chk_out
        LW   r4, AY(r0)
        CMP  r2, r4
        BLT  ai_miss
        ADDI r4, r4, 5
        CMP  r2, r4
        BGT  ai_miss
        ADDI r3, r0, -1         ; hit -> bounce left
        SW   r3, DX(r0)
        LW   r1, BX(r0)
        DEC  r1
        J    store
ai_miss: INC r1                 ; missed -> enter goal gutter x=31 (never land on x=30)
        J    store
chk_out: CMP r1, r0
        BLT  ai_pt              ; left edge passed: blue CPU scores
        CMPI r1, 31
        BGT  pl_pt              ; right edge passed: white player scores
store:  SW   r1, BX(r0)
        SW   r2, BY(r0)
        SLLI r4, r2, 5          ; draw ball (inline plot, 1-cycle LUI colour)
        OR   r4, r4, r1
        LUI  r3, YELLOW_HI
        OR   r4, r4, r3
        SW   r4, 0(r6)

        CALL poll_in            ; second input poll per ball step -> 2x faster response

; ---- computer paddle follows the ball on 3 frames out of 4 (so it can be beaten)
ai:     LW   r1, FRAME(r0)
        INC  r1
        SW   r1, FRAME(r0)
        ANDI r1, r1, 3
        BEQ  frame_end
        LW   r2, AY(r0)
        LW   r1, BY(r0)
        ADDI r1, r1, -2
        CMP  r1, r2
        BLT  aiup
        BGT  aidown
        J    frame_end
aiup:   CMP  r2, r0
        BEQ  frame_end
        ADDI r1, r0, 30
        ADDI r2, r2, 5
        SLLI r4, r2, 5          ; erase bottom pixel inline
        OR   r4, r4, r1
        SW   r4, 0(r6)
        ADDI r2, r2, -6         ; new top = old_ay - 1
        SW   r2, AY(r0)
        SLLI r4, r2, 5          ; draw new top pixel inline
        OR   r4, r4, r1
        LUI  r3, CYAN_HI
        OR   r4, r4, r3
        SW   r4, 0(r6)
        J    frame_end
aidown: CMPI r2, 26
        BEQ  frame_end
        ADDI r1, r0, 30
        SLLI r4, r2, 5          ; erase top pixel inline
        OR   r4, r4, r1
        SW   r4, 0(r6)
        INC  r2
        SW   r2, AY(r0)
        ADDI r2, r2, 5          ; new bottom = new_ay + 5
        SLLI r4, r2, 5          ; draw new bottom pixel inline
        OR   r4, r4, r1
        LUI  r3, CYAN_HI
        OR   r4, r4, r3
        SW   r4, 0(r6)
frame_end:
        J    loop

; ------------------------------------------------------------------ scoring & serve ----
ai_pt:  LW   r1, AIP(r0)
        CALL inc_bcd
        SW   r1, AIP(r0)
        ADDI r3, r0, 1
        SW   r3, DX(r0)
        J    serve
pl_pt:  LW   r1, PTS(r0)
        CALL inc_bcd
        SW   r1, PTS(r0)
        ADDI r3, r0, -1
        SW   r3, DX(r0)
serve:  LW   r1, PTS(r0)        ; scoreboard = WHITE(hi byte BCD) : BLUE(lo byte BCD)
        SLLI r1, r1, 8
        LW   r2, AIP(r0)
        OR   r1, r1, r2
        SW   r1, SCORE(r6)
        ADDI r1, r0, 1          ; redraw left paddle (full 6 pixels)
        LW   r2, PY(r0)
        LUI  r3, WHITE_HI
        CALL paddle
        ADDI r1, r0, 30         ; redraw right paddle (full 6 pixels)
        LW   r2, AY(r0)
        LUI  r3, CYAN_HI
        CALL paddle
        ADDI r1, r0, 16         ; new ball in the middle
        SW   r1, BX(r0)
        LW   r2, FRAME(r0)
        ANDI r2, r2, 15
        ADDI r2, r2, 8
        SW   r2, BY(r0)
        SLLI r4, r2, 5          ; plot reset ball immediately
        OR   r4, r4, r1
        LUI  r3, YELLOW_HI
        OR   r4, r4, r3
        SW   r4, 0(r6)
        J    frame_end

; ------------------------------------------------------------------ subroutines --------
; poll_in: drain Keyboard FIFO completely (eliminating key-repeat lag), then move white
; paddle 2 pixels up ('w'/'W' -> 23) or down ('s'/'S' -> 19).  Clobbers r1..r5.
poll_in:
        CLR  r2                 ; r2 = most recent waiting key
pi_drn: LW   r1, KEY(r6)
        CMP  r1, r0
        BEQ  pi_chk
        MOV  r2, r1             ; keep latest key, flush stale repeats
        J    pi_drn
pi_chk: CMP  r2, r0
        BEQ  pi_ret             ; no key waiting
        ANDI r2, r2, 31         ; 'w'/'W' -> 23, 's'/'S' -> 19
        CMPI r2, 23
        BEQ  pi_up
        CMPI r2, 19
        BEQ  pi_dn
pi_ret: RET

; Move white paddle UP by up to 2 pixels (clamped at 0)
pi_up:  ADDI r5, r0, 2
        LW   r2, PY(r0)
        ADDI r1, r0, 1
        LUI  r3, WHITE_HI
pi_ul:  CMP  r2, r0
        BEQ  pi_ud
        ADDI r4, r2, 5          ; erase bottom pixel (1, py+5)
        SLLI r4, r4, 5
        OR   r4, r4, r1
        SW   r4, 0(r6)
        DEC  r2                 ; new top = py - 1
        SLLI r4, r2, 5          ; draw new top pixel (1, py-1)
        OR   r4, r4, r1
        OR   r4, r4, r3
        SW   r4, 0(r6)
        DEC  r5
        BNE  pi_ul
pi_ud:  SW   r2, PY(r0)
        RET

; Move white paddle DOWN by up to 2 pixels (clamped at 26)
pi_dn:  ADDI r5, r0, 2
        LW   r2, PY(r0)
        ADDI r1, r0, 1
        LUI  r3, WHITE_HI
pi_dl:  CMPI r2, 26
        BEQ  pi_dd
        SLLI r4, r2, 5          ; erase top pixel (1, py)
        OR   r4, r4, r1
        SW   r4, 0(r6)
        INC  r2
        ADDI r4, r2, 5          ; draw new bottom pixel (1, py+5)
        SLLI r4, r4, 5
        OR   r4, r4, r1
        OR   r4, r4, r3
        SW   r4, 0(r6)
        DEC  r5
        BNE  pi_dl
pi_dd:  SW   r2, PY(r0)
        RET

; inc_bcd: increment 2-digit decimal BCD in r1 (00..99, wraps 99 -> 00). Uses r2.
inc_bcd:
        INC  r1
        ANDI r2, r1, 15
        CMPI r2, 10
        BNE  bcd_ok
        ADDI r1, r1, 6
        SRLI r2, r1, 4
        CMPI r2, 10
        BNE  bcd_ok
        CLR  r1
bcd_ok: RET

; paddle: vertical bar of 6 pixels at x=r1 starting at y=r2, colour r3.  Uses r2, r4, r5.
paddle: ADDI r5, r0, 6
pd_l:   SLLI r4, r2, 5
        OR   r4, r4, r1
        OR   r4, r4, r3
        SW   r4, 0(r6)
        INC  r2
        DEC  r5
        BNE  pd_l
        RET
