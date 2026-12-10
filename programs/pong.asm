; =====================================================================================
; SiliconShield-X  PONG   (player = left white paddle, computer = right cyan paddle)
;   click the Keyboard component, then  w = up   s = down
;   SCORE display: high byte = player points, low byte = computer points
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
.equ PY, 4          ; player paddle top
.equ AY, 5          ; computer paddle top
.equ PTS, 6         ; player points
.equ AIP, 7         ; computer points
.equ FRAME, 8
; colours, already shifted into bits 15..10 (RRGGBB)
.equ WHITE,  0xFC00
.equ YELLOW, 0xF000
.equ CYAN,   0x3C00
.equ DELAY,  0      ; extra delay loops per frame (0 = as fast as Logisim allows)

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
        ADDI r1, r0, 1          ; left paddle
        LW   r2, PY(r0)
        LI   r3, WHITE
        CALL paddle
        ADDI r1, r0, 30         ; right paddle
        LW   r2, AY(r0)
        LI   r3, CYAN
        CALL paddle
        ADDI r3, r0, -1         ; first serve towards the player
        SW   r3, DX(r0)
        J    serve

; ------------------------------------------------------------------ main loop ----------
loop:   LW   r1, KEY(r6)        ; 0 when no key waiting
        LI   r2, 'w'
        CMP  r1, r2
        BEQ  up
        LI   r2, 's'
        CMP  r1, r2
        BEQ  down
        J    ai
up:     LW   r2, PY(r0)
        CMP  r2, r0
        BEQ  ai                 ; already at the top
        ADDI r1, r0, 1
        ADDI r2, r2, 5
        CLR  r3
        CALL plot               ; erase bottom pixel
        LW   r2, PY(r0)
        DEC  r2
        SW   r2, PY(r0)
        LI   r3, WHITE
        CALL plot               ; draw new top pixel
        J    ai
down:   LW   r2, PY(r0)
        CMPI r2, 26
        BEQ  ai                 ; already at the bottom
        ADDI r1, r0, 1
        CLR  r3
        CALL plot               ; erase top pixel
        INC  r2
        SW   r2, PY(r0)
        ADDI r2, r2, 5
        LI   r3, WHITE
        CALL plot               ; draw new bottom pixel

; ---- computer paddle follows the ball on 3 frames out of 4 (so it can be beaten)
ai:     LW   r1, FRAME(r0)
        INC  r1
        SW   r1, FRAME(r0)
        ANDI r1, r1, 3
        BEQ  ball
        LW   r2, AY(r0)
        LW   r1, BY(r0)
        ADDI r1, r1, -2
        CMP  r1, r2
        BLT  aiup
        BGT  aidown
        J    ball
aiup:   CMP  r2, r0
        BEQ  ball
        ADDI r1, r0, 30
        ADDI r2, r2, 5
        CLR  r3
        CALL plot
        LW   r2, AY(r0)
        DEC  r2
        SW   r2, AY(r0)
        LI   r3, CYAN
        CALL plot
        J    ball
aidown: CMPI r2, 26
        BEQ  ball
        ADDI r1, r0, 30
        CLR  r3
        CALL plot
        INC  r2
        SW   r2, AY(r0)
        ADDI r2, r2, 5
        LI   r3, CYAN
        CALL plot

; ---- ball
ball:   LW   r1, BX(r0)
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
        BLT  chk_ai
        ADDI r4, r4, 5
        CMP  r2, r4
        BGT  chk_ai
        ADDI r3, r0, 1          ; hit -> bounce right
        SW   r3, DX(r0)
        LW   r1, BX(r0)
        INC  r1
        J    store
chk_ai: CMPI r1, 30             ; reached the computer's paddle column?
        BNE  chk_out
        LW   r4, AY(r0)
        CMP  r2, r4
        BLT  chk_out
        ADDI r4, r4, 5
        CMP  r2, r4
        BGT  chk_out
        ADDI r3, r0, -1         ; hit -> bounce left
        SW   r3, DX(r0)
        LW   r1, BX(r0)
        DEC  r1
        J    store
chk_out: CMP r1, r0
        BLT  ai_pt              ; left edge passed: computer scores
        CMPI r1, 31
        BGT  pl_pt              ; right edge passed: player scores
store:  SW   r1, BX(r0)
        SW   r2, BY(r0)
        SLLI r4, r2, 5          ; draw ball (inline plot)
        OR   r4, r4, r1
        LUI  r3, YELLOW >> 8
        OR   r4, r4, r3
        SW   r4, 0(r6)
        LI   r1, DELAY + 1
dl:     DEC  r1
        BNE  dl
        J    loop

ai_pt:  LW   r1, AIP(r0)
        INC  r1
        SW   r1, AIP(r0)
        ADDI r3, r0, 1
        SW   r3, DX(r0)
        J    serve
pl_pt:  LW   r1, PTS(r0)
        INC  r1
        SW   r1, PTS(r0)
        ADDI r3, r0, -1
        SW   r3, DX(r0)
serve:  LW   r1, PTS(r0)        ; score display = player:computer
        SLLI r1, r1, 8
        LW   r2, AIP(r0)
        OR   r1, r1, r2
        SW   r1, SCORE(r6)
        ADDI r1, r0, 16         ; new ball in the middle
        SW   r1, BX(r0)
        LW   r2, FRAME(r0)
        ANDI r2, r2, 15
        ADDI r2, r2, 8
        SW   r2, BY(r0)
        J    loop

; ------------------------------------------------------------------ subroutines --------
; plot: pixel (r1, r2) in colour r3 (pre-shifted).  Uses r4 only.
plot:   SLLI r4, r2, 5
        OR   r4, r4, r1
        OR   r4, r4, r3
        SW   r4, 0(r6)
        RET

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
