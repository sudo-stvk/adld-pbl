; =====================================================================================
; SiliconShield-X  BRICK BREAKER  (Nokia-style Breakout on 32x32 RGB Display)
;   Select Poke (hand) tool, click the Keyboard box, then a/A = left, d/D = right
;   SCOREBOARD: SCORE (left 2 digits, decimal 00-99) | LIVES (right 2 digits, 03-00)
;   32 bricks (4 rows x 8 cols) stored in SECDED ECC RAM[16..47]
; =====================================================================================
.equ IO,        0xFF00
.equ KEY,       1
.equ SCORE_IO,  2
.equ TTY,       3

; RAM variables (0..15 reachable with off(r0))
.equ BX,        0       ; ball X (0..31)
.equ BY,        1       ; ball Y (0..29 or 31, never 30)
.equ DX,        2       ; ball X velocity (+1 or -1)
.equ DY,        3       ; ball Y velocity (+1 or -1)
.equ PX,        4       ; paddle left X (0..24, width = 8 on y = 30)
.equ PTS,       5       ; score in 2-digit decimal BCD (0x00..0x99)
.equ LIVES,     6       ; lives remaining (3..0)
.equ LEFT,      7       ; bricks remaining (32..0)
.equ BRICKS,    16      ; 32-word brick map in ECC RAM[16..47] (1=alive, 0=broken)

; 6-bit RRGGBB colours shifted to high byte (1-cycle LUI)
.equ WHITE_HI,  0xFC
.equ YELLOW_HI, 0xF0
.equ RED_HI,    0xC0
.equ GREEN_HI,  0x30
.equ CYAN_HI,   0x3C

start:  LI   r6, IO
        LI   r1, 'B'
        SW   r1, TTY(r6)
        LI   r1, 'R'
        SW   r1, TTY(r6)
        LI   r1, 'I'
        SW   r1, TTY(r6)
        LI   r1, 'C'
        SW   r1, TTY(r6)
        LI   r1, 'K'
        SW   r1, TTY(r6)
        LI   r1, 'S'
        SW   r1, TTY(r6)
        LI   r1, ' '
        SW   r1, TTY(r6)
        LI   r1, 'a'
        SW   r1, TTY(r6)
        LI   r1, '/'
        SW   r1, TTY(r6)
        LI   r1, 'd'
        SW   r1, TTY(r6)
        ADDI r1, r0, 12         ; initial paddle X so first new_game erases safely
        SW   r1, PX(r0)
        ADDI r1, r0, 16
        SW   r1, BX(r0)
        ADDI r1, r0, 28
        SW   r1, BY(r0)

; ------------------------------------------------------------------ new game -----------
new_game:
        ; erase old ball & old paddle cleanly (important on restart after WIN / GAME OVER)
        LW   r1, BX(r0)
        LW   r2, BY(r0)
        SLLI r4, r2, 5
        OR   r4, r4, r1
        SW   r4, 0(r6)
        LW   r1, PX(r0)
        CLR  r3
        CALL draw_pad           ; erase old 8-px paddle on y=30
        ; reset state
        SW   r0, PTS(r0)
        ADDI r1, r0, 3
        SW   r1, LIVES(r0)
        LI   r1, 32
        SW   r1, LEFT(r0)
        ADDI r1, r0, 12
        SW   r1, PX(r0)
        CALL draw_wall          ; fill ECC RAM[16..47] = 1 and draw all 32 bricks
        CALL show_score
        J    serve

; ------------------------------------------------------------------ serve ball ---------
serve:  LW   r1, PX(r0)
        LUI  r3, WHITE_HI
        CALL draw_pad           ; ensure full 8-px white paddle at y=30
        LW   r1, PX(r0)
        ADDI r1, r1, 4          ; launch ball from center of paddle
        SW   r1, BX(r0)
        ADDI r2, r0, 28         ; row 28 (safely above paddle row 30)
        SW   r2, BY(r0)
        ADDI r3, r0, 1
        SW   r3, DX(r0)
        ADDI r3, r0, -1         ; launch upward toward bricks
        SW   r3, DY(r0)
        SLLI r4, r2, 5          ; plot reset ball immediately
        OR   r4, r4, r1
        LUI  r3, YELLOW_HI
        OR   r4, r4, r3
        SW   r4, 0(r6)
        J    frame_end

; ------------------------------------------------------------------ main loop ----------
loop:   CALL poll_in            ; poll #1 before ball step (zero FIFO lag)

        ; ---- erase old ball
        LW   r1, BX(r0)
        LW   r2, BY(r0)
        SLLI r4, r2, 5
        OR   r4, r4, r1
        SW   r4, 0(r6)

        ; ---- horizontal step & left/right wall bounce
        LW   r3, DX(r0)
        ADD  r1, r1, r3         ; nx
        CMP  r1, r0
        BLT  hflip
        CMPI r1, 31
        BGT  hflip
        J    hok
hflip:  NEG  r3, r3
        SW   r3, DX(r0)
        LW   r1, BX(r0)
        ADD  r1, r1, r3
hok:
        ; ---- vertical step & top wall bounce
        LW   r3, DY(r0)
        ADD  r2, r2, r3         ; ny
        CMP  r2, r0
        BGE  chk_brk
        ADDI r3, r0, 1          ; hit top wall y=0 -> bounce down
        SW   r3, DY(r0)
        ADDI r2, r0, 1

        ; ---- brick collision check (rows y = 2, 4, 6, 8)
chk_brk:
        ADDI r4, r2, -2         ; r4 = ny - 2 (0, 2, 4, 6 for brick rows)
        CMP  r4, r0
        BLT  chk_pad
        CMPI r4, 6
        BGT  chk_pad
        ANDI r5, r4, 1
        BNE  chk_pad
        SLLI r4, r4, 2          ; ((ny - 2) >> 1) << 3 = (ny - 2) << 2
        SRLI r5, r1, 2          ; col = nx >> 2 (0..7)
        OR   r4, r4, r5         ; brick index 0..31
        LW   r3, BRICKS(r4)     ; check ECC RAM[16 + idx]
        CMP  r3, r0
        BEQ  chk_pad            ; already broken -> ball passes through freely

        ; ---- HIT A BRICK!
        SW   r0, BRICKS(r4)     ; mark brick broken in ECC RAM
        SLLI r4, r5, 2          ; brick left x = col * 4
        SLLI r5, r2, 5          ; y << 5
        OR   r5, r5, r4         ; pixel (4c, y) colour 0
        SW   r5, 0(r6)
        INC  r5                 ; pixel (4c+1, y) colour 0
        SW   r5, 0(r6)
        INC  r5                 ; pixel (4c+2, y) colour 0
        SW   r5, 0(r6)
        ; bounce ball vertically back to the odd gap row it came from
        LW   r3, DY(r0)
        NEG  r3, r3
        SW   r3, DY(r0)
        LW   r2, BY(r0)         ; ny = old_BY (guaranteed odd empty row)
        ; increment BCD score & check WIN
        MOV  r5, r1             ; save nx in r5
        LW   r1, PTS(r0)
        CALL inc_bcd
        SW   r1, PTS(r0)
        CALL show_score
        MOV  r1, r5             ; restore nx
        LW   r4, LEFT(r0)
        DEC  r4
        SW   r4, LEFT(r0)
        CMP  r4, r0
        BEQ  win_game
        J    store_ball

        ; ---- paddle collision check (y = 30, never land on y = 30)
chk_pad:
        CMPI r2, 30
        BNE  chk_bot
        LW   r4, PX(r0)
        CMP  r1, r4
        BLT  pad_miss
        ADDI r5, r4, 7          ; right edge = PX + 7
        CMP  r1, r5
        BGT  pad_miss
        ; paddle HIT -> bounce UP to y=28 and steer DX by left/right half
        ADDI r3, r0, -1
        SW   r3, DY(r0)
        ADDI r2, r0, 28
        ADDI r4, r4, 4          ; midpoint = PX + 4
        CMP  r1, r4
        BLT  go_left
        ADDI r3, r0, 1
        SW   r3, DX(r0)
        J    store_ball
go_left:
        ADDI r3, r0, -1
        SW   r3, DX(r0)
        J    store_ball
pad_miss:
        INC  r2                 ; skip y=30 -> gutter y=31 (disjoint from paddle)
        J    store_ball

        ; ---- bottom edge check (y > 31 -> lose life)
chk_bot:
        CMPI r2, 31
        BGT  lose_life

store_ball:
        SW   r1, BX(r0)
        SW   r2, BY(r0)
        SLLI r4, r2, 5
        OR   r4, r4, r1
        LUI  r3, YELLOW_HI
        OR   r4, r4, r3
        SW   r4, 0(r6)

        CALL poll_in            ; poll #2 after ball step -> 2x faster paddle response
frame_end:
        J    loop

; ------------------------------------------------------------------ life / win / over --
lose_life:
        LW   r1, LIVES(r0)
        DEC  r1
        SW   r1, LIVES(r0)
        CALL show_score
        LW   r1, LIVES(r0)
        CMP  r1, r0
        BEQ  game_over
        J    serve

win_game:
        SW   r1, BX(r0)         ; save final ball coords so new_game erases cleanly
        SW   r2, BY(r0)
        LI   r1, 10
        SW   r1, TTY(r6)
        LI   r1, 'W'
        SW   r1, TTY(r6)
        LI   r1, 'I'
        SW   r1, TTY(r6)
        LI   r1, 'N'
        SW   r1, TTY(r6)
        LI   r1, '!'
        SW   r1, TTY(r6)
        J    wait_restart

game_over:
        LI   r1, 10
        SW   r1, TTY(r6)
        LI   r1, 'G'
        SW   r1, TTY(r6)
        LI   r1, 'A'
        SW   r1, TTY(r6)
        LI   r1, 'M'
        SW   r1, TTY(r6)
        LI   r1, 'E'
        SW   r1, TTY(r6)
        LI   r1, ' '
        SW   r1, TTY(r6)
        LI   r1, 'O'
        SW   r1, TTY(r6)
        LI   r1, 'V'
        SW   r1, TTY(r6)
        LI   r1, 'E'
        SW   r1, TTY(r6)
        LI   r1, 'R'
        SW   r1, TTY(r6)

wait_restart:
        LW   r1, KEY(r6)        ; wait for any keypress to restart
        CMP  r1, r0
        BEQ  wait_restart
wr_fl:  LW   r1, KEY(r6)        ; flush any remaining buffered repeats
        CMP  r1, r0
        BNE  wr_fl
        J    new_game

; ------------------------------------------------------------------ subroutines --------
; poll_in: drain Keyboard FIFO completely (zero lag), move white paddle 2 px left (a/A)
; or right (d/D) on row y=30 (PX in 0..24). Clobbers r1..r5.
poll_in:
        CLR  r2
pi_drn: LW   r1, KEY(r6)
        CMP  r1, r0
        BEQ  pi_chk
        MOV  r2, r1
        J    pi_drn
pi_chk: CMP  r2, r0
        BEQ  pi_ret
        ANDI r2, r2, 31         ; 'a'/'A' -> 1, 'd'/'D' -> 4
        CMPI r2, 1
        BEQ  pi_left
        CMPI r2, 4
        BEQ  pi_right
pi_ret: RET

; Move paddle LEFT up to 2 pixels (clamped at 0)
pi_left:
        ADDI r5, r0, 2
        LW   r1, PX(r0)
        LI   r2, 30 << 5        ; row 30 pre-shifted (0x03C0)
        LUI  r3, WHITE_HI
pi_ll:  CMP  r1, r0
        BEQ  pi_ld
        ADDI r4, r1, 7          ; erase rightmost pixel (PX+7, 30)
        OR   r4, r4, r2
        SW   r4, 0(r6)
        DEC  r1                 ; new left X = PX - 1
        OR   r4, r1, r2         ; draw new leftmost pixel (PX-1, 30)
        OR   r4, r4, r3
        SW   r4, 0(r6)
        DEC  r5
        BNE  pi_ll
pi_ld:  SW   r1, PX(r0)
        RET

; Move paddle RIGHT up to 2 pixels (clamped at 24)
pi_right:
        ADDI r5, r0, 2
        LW   r1, PX(r0)
        LI   r2, 30 << 5        ; row 30 pre-shifted (0x03C0)
        LUI  r3, WHITE_HI
pi_rl:  CMPI r1, 24
        BEQ  pi_rd
        OR   r4, r1, r2         ; erase leftmost pixel (PX, 30)
        SW   r4, 0(r6)
        INC  r1
        ADDI r4, r1, 7          ; draw new rightmost pixel (PX+7, 30)
        OR   r4, r4, r2
        OR   r4, r4, r3
        SW   r4, 0(r6)
        DEC  r5
        BNE  pi_rl
pi_rd:  SW   r1, PX(r0)
        RET

; show_score: pack (PTS << 8) | LIVES -> SCORE display (0xFF02). Clobbers r3, r4.
show_score:
        LW   r3, PTS(r0)
        SLLI r3, r3, 8
        LW   r4, LIVES(r0)
        OR   r3, r3, r4
        SW   r3, SCORE_IO(r6)
        RET

; inc_bcd: increment 2-digit decimal BCD in r1 (00..99, wraps 99 -> 00). Uses r3.
inc_bcd:
        INC  r1
        ANDI r3, r1, 15
        CMPI r3, 10
        BNE  bcd_ok
        ADDI r1, r1, 6
        SRLI r3, r1, 4
        CMPI r3, 10
        BNE  bcd_ok
        CLR  r1
bcd_ok: RET

; draw_pad: draw 8-pixel horizontal paddle at (r1..r1+7, 30) in colour r3. Uses r1, r2, r4, r5.
draw_pad:
        LI   r2, 30 << 5
        ADDI r5, r0, 8
dp_l:   OR   r4, r1, r2
        OR   r4, r4, r3
        SW   r4, 0(r6)
        INC  r1
        DEC  r5
        BNE  dp_l
        RET

; draw_wall: initialize ECC RAM[16..47]=1 and draw 4 color-coded rows of 8 bricks (3x1 px each)
draw_wall:
        MOV  r5, r7             ; save return address
        ADDI r1, r0, 0          ; row index 0 (y=2) -> Red
        LUI  r3, RED_HI
        CALL draw_row
        ADDI r1, r0, 1          ; row index 1 (y=4) -> Yellow
        LUI  r3, YELLOW_HI
        CALL draw_row
        ADDI r1, r0, 2          ; row index 2 (y=6) -> Green
        LUI  r3, GREEN_HI
        CALL draw_row
        ADDI r1, r0, 3          ; row index 3 (y=8) -> Cyan
        LUI  r3, CYAN_HI
        CALL draw_row
        JR   r5

; draw_row: draw 8 bricks in row r1 (0..3) with colour r3, setting ECC RAM[16+r1*8..+7]=1
; Preserves r5 (draw_wall return address), r6 (IO base), and r7 (return address).
draw_row:
        SLLI r2, r1, 1          ; 2*r1
        ADDI r2, r2, 2          ; y = 2 + 2*r1
        SLLI r2, r2, 5          ; y << 5
        OR   r2, r2, r3         ; r2 = (y << 5) | colour
        SLLI r1, r1, 3          ; r1 = brick index (r1 * 8)
        CLR  r4                 ; r4 = x (0, 4, 8, ..., 28)
dr_l:   ADDI r3, r0, 1
        SW   r3, BRICKS(r1)     ; ECC RAM[16 + idx] = 1
        OR   r3, r2, r4         ; pixel (x, y) in colour
        SW   r3, 0(r6)
        INC  r3                 ; pixel (x+1, y)
        SW   r3, 0(r6)
        INC  r3                 ; pixel (x+2, y)
        SW   r3, 0(r6)
        INC  r1                 ; next brick index
        ADDI r4, r4, 4          ; next brick x += 4
        CMPI r4, 32
        BNE  dr_l
        RET
