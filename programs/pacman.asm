; =====================================================================================
; SiliconShield-X v2 : 128x128 4-GHOST PAC-MAN (Timer IRQ/RETI + LFSR + DED Rollback)
;   Controls: Poke (hand) tool -> Keyboard box -> w/a/s/d (buffered corner turning)
;   Display : Seamless 4x4 tiled 128x128 RGB Video (16x16 maze, 8x8 px tiles, 6x6 sprites)
;   Score   : Decimal SCORE/10 (left 2 digits) | LIVES (right 2 digits, 03..00)
;   ECC RAM : 0x0000..0x00FF = 16x16 maze (0=empty,1=wall,2=pellet,3=power,4=gate)
;             0x0100..0x0127 = Pac-Man + 4 ghosts (Blinky, Pinky, Inky, Clyde; 8 words each)
;             0x0140..0x015F = game state (score, lives, pellets, timers, combo, level)
; =====================================================================================
.equ IO,        0xFF00
.equ KEY,       1
.equ SCORE_IO,  2
.equ TTY,       3
.equ VID_X,     4
.equ VID_Y,     5
.equ VID_PLOT,  6
.equ VID_RST,   7
.equ LFSR,      8
.equ TMR_PER,   9
.equ TMR_CTRL,  10
.equ CHKPT,     11

; Entity table in ECC RAM (0x0100..0x0127, 8 words per entity)
.equ PAC_BASE,  0x0100
.equ GH0_BASE,  0x0108  ; Blinky (Red, direct chase)
.equ GH1_BASE,  0x0110  ; Pinky  (Pink, 4 tiles ahead)
.equ GH2_BASE,  0x0118  ; Inky   (Cyan, Blinky-reflected flank)
.equ GH3_BASE,  0x0120  ; Clyde  (Orange, shy chase/scatter)

; Game state block in ECC RAM (0x0140..0x015F)
.equ ST_BASE,   0x0140
.equ S_SCORE,   0       ; exact 16-bit score (10/50/200/400/800/1600)
.equ S_LIVES,   1       ; lives (3..0)
.equ S_PELLETS, 2       ; pellets remaining (114..0)
.equ S_MODE,    3       ; mode_timer (0..19 scatter, 20..79 chase)
.equ S_FRIGHT,  4       ; fright_timer (24..0)
.equ S_COMBO,   5       ; ghost eat combo (200 -> 400 -> 800 -> 1600)
.equ S_LEVEL,   6       ; level (1..)
.equ S_TICK,    7       ; set to 1 by Timer ISR
.equ S_BCD,     8       ; 2-digit decimal BCD of (score / 10) for left Hex pair
.equ S_GIDX,    9       ; current ghost index (0..3)
.equ S_TX,      10      ; ghost target X
.equ S_TY,      11      ; ghost target Y
.equ S_BDIR,    12      ; best direction scratch
.equ S_BDIST,   13      ; best distance scratch
.equ S_RET1,    14      ; saved return address (level 1)
.equ S_RET2,    15      ; saved return address (level 2)
.equ S_CURB,    16      ; current entity base ptr
.equ S_TMP1,    17
.equ S_TMP2,    18
.equ S_TMP3,    19
.equ S_TMP4,    20
.equ S_TMP5,    21
.equ S_GTURN,   22      ; round-robin ghost turn (0..3 -> 1 ghost per tick for ultra-snappy Pac-Man!)

; 6-bit RRGGBB colours (written directly to VID_PLOT 0xFF06)
.equ C_BLACK,   0x00
.equ C_BLUE,    0x03    ; maze wall & frightened ghost
.equ C_CYAN,    0x0F    ; Inky
.equ C_RED,     0x30    ; Blinky
.equ C_PINK,    0x33    ; Pinky & ghost gate
.equ C_ORANGE,  0x38    ; Clyde
.equ C_YELLOW,  0x3C    ; Pac-Man
.equ C_PELLET,  0x3E    ; small pellet
.equ C_WHITE,   0x3F    ; power pellet & ghost eyes

; =====================================================================================
; VECTOR TABLE (0x0000 = reset, 0x0002 = hardware Timer IRQ vector)
; =====================================================================================
.org 0x0000
        J    start
        NOP
irq_vec:
        J    isr

; Timer ISR: entered only while wait_tick has TIMER_IE=1 and r4 = ST_BASE (0x0140)
isr:    ADDI r1, r0, 1
        SW   r1, S_TICK(r4)     ; signal frame tick
        ADDI r1, r0, 2          ; ack IRQ_PENDING (bit1=1) and disarm TIMER_IE (bit0=0)
        SW   r1, TMR_CTRL(r6)
        RETI

; =====================================================================================
; STARTUP, MAIN FRAME LOOP & ENTITY INIT
; =====================================================================================
start:  LI   r6, IO
        LI   r1, 'P'
        SW   r1, TTY(r6)
        LI   r1, 'A'
        SW   r1, TTY(r6)
        LI   r1, 'C'
        SW   r1, TTY(r6)
        LI   r1, 'M'
        SW   r1, TTY(r6)
        LI   r1, 'A'
        SW   r1, TTY(r6)
        LI   r1, 'N'
        SW   r1, TTY(r6)
        LI   r1, 100            ; fast hardware timer heartbeat (~100 cyc -> zero wasted idle wait!)
        SW   r1, TMR_PER(r6)

new_game:
        LI   r4, ST_BASE
        SW   r0, S_SCORE(r4)
        SW   r0, S_BCD(r4)
        ADDI r1, r0, 3
        SW   r1, S_LIVES(r4)
        ADDI r1, r0, 1
        SW   r1, S_LEVEL(r4)

new_level:
        LI   r4, ST_BASE
        SW   r0, S_MODE(r4)
        SW   r0, S_FRIGHT(r4)
        SW   r0, S_TICK(r4)
        SW   r0, S_GTURN(r4)
        LI   r1, 200
        SW   r1, S_COMBO(r4)
        LI   r1, 114
        SW   r1, S_PELLETS(r4)
        LI   r1, init_maze
        JR   r1                 ; far jump to maze initializer & initial render

after_maze:
        CALL reset_entities
        CALL show_hud
        LI   r7, wait_tick
        LI   r1, draw_all_ents
        JR   r1                 ; tail far-call -> returns directly to wait_tick!

; ------------------------------------------------------------------ main frame loop ----
wait_tick:
        LI   r4, ST_BASE
        SW   r0, S_TICK(r4)
        ADDI r1, r0, 1          ; enable TIMER_IE = 1
        SW   r1, TMR_CTRL(r6)
wt_spin:
        LW   r1, S_TICK(r4)
        CMP  r1, r0
        BEQ  wt_spin
        SW   r0, S_TICK(r4)

        ; Snapshot R1..R7, FLAGS, PC+1 into DED Shadow Bank at start of EVERY frame tick!
        SW   r0, CHKPT(r6)

        ; 1. Poll & drain keyboard FIFO (buffered corner turning: w/a/s/d)
        CALL poll_keys

        ; 2. Advance mode_timer (0..19 scatter, 20..79 chase) & fright_timer
        LI   r4, ST_BASE
        LW   r1, S_MODE(r4)
        INC  r1
        LI   r2, 80
        CMP  r1, r2
        BLT  md_ok
        CLR  r1
md_ok:  SW   r1, S_MODE(r4)
        LW   r1, S_FRIGHT(r4)
        CMP  r1, r0
        BEQ  fr_done
        DEC  r1
        SW   r1, S_FRIGHT(r4)
        CMP  r1, r0
        BNE  fr_done
        LI   r2, GH0_BASE
        ADDI r3, r0, 4
fr_clr: LW   r1, 3(r2)
        CMPI r1, 1
        BNE  fr_nx
        SW   r0, 3(r2)
fr_nx:  ADDI r2, r2, 8
        DEC  r3
        BNE  fr_clr
fr_done:

        ; 3. Move Pac-Man -> check collisions -> check level clear
        LI   r7, after_pac
        LI   r1, step_pacman
        JR   r1
after_pac:
        LI   r7, after_cc1
        LI   r1, check_collisions
        JR   r1
after_cc1:
        LI   r4, ST_BASE
        LW   r1, S_PELLETS(r4)
        CMP  r1, r0
        BNE  do_ghosts
        LW   r1, S_LEVEL(r4)
        INC  r1
        SW   r1, S_LEVEL(r4)
        LI   r1, 10
        SW   r1, TTY(r6)
        LI   r1, 'L'
        SW   r1, TTY(r6)
        LI   r1, 'V'
        SW   r1, TTY(r6)
        LI   r1, 'L'
        SW   r1, TTY(r6)
        LI   r1, '!'
        SW   r1, TTY(r6)
        J    new_level

do_ghosts:
        ; 4. Update 1 ghost on every 2nd tick (round-robin Blinky->Pinky->Inky->Clyde) for ~5x faster Pac-Man!
        LI   r4, ST_BASE
        LW   r1, S_MODE(r4)
        ANDI r1, r1, 1
        BEQ  skip_ghost
        LI   r1, update_ghosts
        JR   r1
after_ghosts:
        CALL poll_keys
        LI   r7, wait_tick
        LI   r1, check_collisions
        JR   r1
skip_ghost:
        CALL poll_keys
        J    wait_tick

; reset_entities: place Pac-Man at (7,11) and 4 ghosts (Blinky, Pinky, Inky, Clyde)
reset_entities:
        LI   r4, PAC_BASE
        ADDI r1, r0, 7
        SW   r1, 0(r4)
        ADDI r1, r0, 11
        SW   r1, 1(r4)
        ADDI r1, r0, 3
        SW   r1, 2(r4)
        SW   r1, 3(r4)
        LI   r1, C_YELLOW
        SW   r1, 4(r4)
        ; Blinky (Ghost 0): (7, 5) outside house, Red, scatter (14, 1)
        LI   r4, GH0_BASE
        ADDI r1, r0, 7
        SW   r1, 0(r4)
        ADDI r1, r0, 5
        SW   r1, 1(r4)
        ADDI r1, r0, 3
        SW   r1, 2(r4)
        SW   r0, 3(r4)
        LI   r1, C_RED
        SW   r1, 4(r4)
        ADDI r1, r0, 14
        SW   r1, 5(r4)
        ADDI r1, r0, 1
        SW   r1, 6(r4)
        ; Pinky (Ghost 1): (7, 7) in house, Pink, scatter (1, 1)
        LI   r4, GH1_BASE
        ADDI r1, r0, 7
        SW   r1, 0(r4)
        SW   r1, 1(r4)
        SW   r0, 2(r4)
        SW   r0, 3(r4)
        LI   r1, C_PINK
        SW   r1, 4(r4)
        ADDI r1, r0, 1
        SW   r1, 5(r4)
        SW   r1, 6(r4)
        ; Inky (Ghost 2): (8, 7) in house, Cyan, scatter (14, 14)
        LI   r4, GH2_BASE
        ADDI r1, r0, 8
        SW   r1, 0(r4)
        ADDI r1, r0, 7
        SW   r1, 1(r4)
        SW   r0, 2(r4)
        SW   r0, 3(r4)
        LI   r1, C_CYAN
        SW   r1, 4(r4)
        ADDI r1, r0, 14
        SW   r1, 5(r4)
        SW   r1, 6(r4)
        ; Clyde (Ghost 3): (6, 7) in house, Orange, scatter (1, 14)
        LI   r4, GH3_BASE
        ADDI r1, r0, 6
        SW   r1, 0(r4)
        ADDI r1, r0, 7
        SW   r1, 1(r4)
        ADDI r1, r0, 1
        SW   r1, 2(r4)
        SW   r0, 3(r4)
        LI   r1, C_ORANGE
        SW   r1, 4(r4)
        ADDI r1, r0, 1
        SW   r1, 5(r4)
        ADDI r1, r0, 14
        SW   r1, 6(r4)
        RET

; poll_keys: drain Keyboard FIFO completely -> update Pac-Man buffered next_dir
poll_keys:
        CLR  r2
pk_drn: LW   r1, KEY(r6)
        CMP  r1, r0
        BEQ  pk_chk
        MOV  r2, r1
        J    pk_drn
pk_chk: CMP  r2, r0
        BEQ  pk_ret
        ANDI r2, r2, 31
        LI   r3, PAC_BASE
        CMPI r2, 23             ; 'w'/'W' -> Up (0)
        BNE  pk_r
        SW   r0, 3(r3)
        RET
pk_r:   CMPI r2, 4              ; 'd'/'D' -> Right (1)
        BNE  pk_d
        ADDI r1, r0, 1
        SW   r1, 3(r3)
        RET
pk_d:   CMPI r2, 19             ; 's'/'S' -> Down (2)
        BNE  pk_l
        ADDI r1, r0, 2
        SW   r1, 3(r3)
        RET
pk_l:   CMPI r2, 1              ; 'a'/'A' -> Left (3)
        BNE  pk_ret
        ADDI r1, r0, 3
        SW   r1, 3(r3)
pk_ret: RET

; show_hud: display (SCORE_BCD << 8) | LIVES on 4x Hex Digit Displays (0xFF02)
show_hud:
        LI   r4, ST_BASE
        LW   r1, S_BCD(r4)
        SLLI r1, r1, 8
        LW   r2, S_LIVES(r4)
        OR   r1, r1, r2
        SW   r1, SCORE_IO(r6)
        RET

; add_points: add r1 to S_SCORE, and add r2 (points/10) to 2-digit decimal S_BCD (00..99)
add_points:
        LI   r4, ST_BASE
        LW   r3, S_SCORE(r4)
        ADD  r3, r3, r1
        SW   r3, S_SCORE(r4)
        LW   r3, S_BCD(r4)
ap_l:   CMP  r2, r0
        BEQ  ap_done
        INC  r3
        ANDI r5, r3, 15
        CMPI r5, 10
        BNE  ap_ok
        ADDI r3, r3, 6
        SRLI r5, r3, 4
        CMPI r5, 10
        BNE  ap_ok
        CLR  r3
ap_ok:  DEC  r2
        J    ap_l
ap_done:
        SW   r3, S_BCD(r4)
        J    show_hud

; =====================================================================================
; PAC-MAN MOVEMENT, PELLETS & COLLISIONS
; =====================================================================================
check_collisions:
        LI   r4, ST_BASE
        SW   r7, S_RET1(r4)
        LI   r1, PAC_BASE
        LW   r3, 0(r1)          ; r3 = pac_x
        LW   r4, 1(r1)          ; r4 = pac_y
        LI   r2, GH0_BASE       ; r2 = ghost ptr
        ADDI r5, r0, 4          ; r5 = ghosts remaining
cc_l:   LW   r1, 0(r2)
        CMP  r1, r3
        BNE  cc_nx
        LW   r1, 1(r2)
        CMP  r1, r4
        BNE  cc_nx
        LW   r1, 3(r2)
        CMPI r1, 2
        BEQ  cc_nx
        LI   r4, ST_BASE
        SW   r2, S_CURB(r4)
        SW   r5, S_GIDX(r4)
        CMPI r1, 1
        BNE  cc_die
        ; Eat frightened ghost (combo 200 -> 400 -> 800 -> 1600)
        ADDI r1, r0, 2
        SW   r1, 3(r2)
        LW   r1, S_COMBO(r4)
        SLLI r3, r1, 1
        LI   r5, 1600
        CMP  r3, r5
        BGT  cc_cap
        SW   r3, S_COMBO(r4)
        J    cc_pts
cc_cap: SW   r5, S_COMBO(r4)
cc_pts: ADDI r2, r0, 20
        LI   r5, 200
        CMP  r1, r5
        BEQ  cc_add
        LI   r2, 40
        LI   r5, 400
        CMP  r1, r5
        BEQ  cc_add
        LI   r2, 80
        LI   r5, 800
        CMP  r1, r5
        BEQ  cc_add
        LI   r2, 60
cc_add: CALL add_points
        LI   r4, ST_BASE
        LW   r2, S_CURB(r4)
        LW   r5, S_GIDX(r4)
        LI   r1, PAC_BASE
        LW   r3, 0(r1)
        LW   r4, 1(r1)
        J    cc_nx
cc_die: CALL erase_all_ents
        LI   r4, ST_BASE
        LW   r1, S_LIVES(r4)
        DEC  r1
        SW   r1, S_LIVES(r4)
        CALL show_hud
        LI   r4, ST_BASE
        LW   r1, S_LIVES(r4)
        CMP  r1, r0
        BNE  cc_resp
        LI   r1, 10
        SW   r1, TTY(r6)
        LI   r1, 'O'
        SW   r1, TTY(r6)
        LI   r1, 'V'
        SW   r1, TTY(r6)
        LI   r1, 'E'
        SW   r1, TTY(r6)
        LI   r1, 'R'
        SW   r1, TTY(r6)
        LI   r1, new_game
        JR   r1
cc_resp:
        SW   r0, S_FRIGHT(r4)
        LI   r7, cc_r2
        LI   r1, reset_entities
        JR   r1
cc_r2:  CALL draw_all_ents
        LI   r4, ST_BASE
        LW   r7, S_RET1(r4)
        RET
cc_nx:  ADDI r2, r2, 8
        DEC  r5
        BNE  cc_l
        LI   r4, ST_BASE
        LW   r7, S_RET1(r4)
        RET

draw_all_ents:
        LI   r4, ST_BASE
        SW   r7, S_CURB(r4)
        LI   r4, PAC_BASE
        LW   r1, 0(r4)
        LW   r2, 1(r4)
        LW   r3, 4(r4)
        CLR  r5
        LI   r7, dae_p2
        LI   r4, draw_sprite
        JR   r4
dae_p2: LI   r4, ST_BASE
        SW   r0, S_GIDX(r4)
dae_l:  LI   r4, ST_BASE
        LW   r1, S_GIDX(r4)
        SLLI r1, r1, 3
        LI   r2, GH0_BASE
        ADD  r2, r2, r1
        LW   r1, 0(r2)
        LW   r3, 3(r2)
        LW   r4, 4(r2)
        LW   r2, 1(r2)
        ADDI r5, r0, 1
        CMPI r3, 1
        BNE  dae_e
        LI   r4, C_BLUE
        J    dae_d
dae_e:  CMPI r3, 2
        BNE  dae_d
        ADDI r5, r0, 2
dae_d:  MOV  r3, r4
        LI   r7, dae_n2
        LI   r4, draw_sprite
        JR   r4
dae_n2: LI   r4, ST_BASE
        LW   r1, S_GIDX(r4)
        INC  r1
        SW   r1, S_GIDX(r4)
        CMPI r1, 4
        BLT  dae_l
        LW   r7, S_CURB(r4)
        RET

erase_all_ents:
        LI   r4, ST_BASE
        SW   r7, S_CURB(r4)
        LI   r5, PAC_BASE
        LW   r1, 0(r5)
        LW   r2, 1(r5)
        CALL erase_and_restore_tile
        LI   r4, ST_BASE
        SW   r0, S_GIDX(r4)
eae_l:  LI   r4, ST_BASE
        LW   r1, S_GIDX(r4)
        SLLI r1, r1, 3
        LI   r2, GH0_BASE
        ADD  r2, r2, r1
        LW   r1, 0(r2)
        LW   r2, 1(r2)
        CALL erase_and_restore_tile
        LI   r4, ST_BASE
        LW   r1, S_GIDX(r4)
        INC  r1
        SW   r1, S_GIDX(r4)
        CMPI r1, 4
        BLT  eae_l
        LW   r7, S_CURB(r4)
        RET

step_pacman:
        LI   r4, ST_BASE
        SW   r7, S_RET1(r4)
        LI   r5, PAC_BASE
        LW   r1, 0(r5)
        LW   r2, 1(r5)
        LW   r3, 3(r5)          ; try buffered next_dir first
        CALL step_dir
        CALL get_tile
        CMPI r3, 1
        BEQ  sp_trycur
        CMPI r3, 4
        BEQ  sp_trycur
        LI   r5, PAC_BASE
        LW   r3, 3(r5)
        SW   r3, 2(r5)
        J    sp_move
sp_trycur:
        LI   r5, PAC_BASE
        LW   r1, 0(r5)
        LW   r2, 1(r5)
        LW   r3, 2(r5)
        CALL step_dir
        CALL get_tile
        CMPI r3, 1
        BEQ  sp_stay
        CMPI r3, 4
        BEQ  sp_stay
sp_move:
        LI   r4, ST_BASE
        SW   r1, S_TX(r4)       ; save new (x, y)
        SW   r2, S_TY(r4)
        LI   r5, PAC_BASE
        LW   r1, 0(r5)          ; erase old tile (always empty after Pac-Man)
        LW   r2, 1(r5)
        SLLI r1, r1, 3
        INC  r1
        SW   r1, S_TMP1(r4)
        SLLI r2, r2, 3
        INC  r2
        SW   r2, S_TMP2(r4)
        ADDI r1, r0, 6
        SW   r1, S_TMP3(r4)
        SW   r1, S_TMP4(r4)
        SW   r0, S_TMP5(r4)
        CALL fill_rect
        LI   r4, ST_BASE
        LW   r1, S_TX(r4)       ; restore new (x, y)
        LW   r2, S_TY(r4)
        LI   r5, PAC_BASE
        SW   r1, 0(r5)
        SW   r2, 1(r5)
        SLLI r4, r2, 4
        OR   r4, r4, r1
        LW   r3, 0(r4)
        CMPI r3, 2              ; pellet (+10)
        BNE  sp_pow
        SW   r0, 0(r4)
        LI   r4, ST_BASE
        LW   r1, S_PELLETS(r4)
        DEC  r1
        SW   r1, S_PELLETS(r4)
        ADDI r1, r0, 10
        ADDI r2, r0, 1
        LI   r7, sp_stay
        LI   r4, add_points
        JR   r4
sp_pow: CMPI r3, 3              ; power pellet (+50 + frightened mode)
        BNE  sp_stay
        SW   r0, 0(r4)
        LI   r4, ST_BASE
        LW   r1, S_PELLETS(r4)
        DEC  r1
        SW   r1, S_PELLETS(r4)
        ADDI r1, r0, 24
        SW   r1, S_FRIGHT(r4)
        LI   r1, 200
        SW   r1, S_COMBO(r4)
        LI   r2, GH0_BASE
        ADDI r3, r0, 4
sp_fr:  LW   r1, 3(r2)
        CMPI r1, 2
        BEQ  sp_fnx
        ADDI r1, r0, 1
        SW   r1, 3(r2)
        LW   r1, 2(r2)
        ADDI r5, r0, 2
        XOR  r1, r1, r5
        SW   r1, 2(r2)
sp_fnx: ADDI r2, r2, 8
        DEC  r3
        BNE  sp_fr
        LI   r1, 50
        ADDI r2, r0, 5
        LI   r7, sp_stay
        LI   r4, add_points
        JR   r4
sp_stay:
        LI   r5, PAC_BASE
        LW   r1, 0(r5)
        LW   r2, 1(r5)
        LW   r3, 4(r5)
        CLR  r5
        CALL draw_sprite
        LI   r4, ST_BASE
        LW   r7, S_RET1(r4)
        RET

; =====================================================================================
; SHARED GRAPHICS & GRID PRIMITIVES (center of ROM -> reachable by both Pac-Man & Ghosts)
; =====================================================================================
step_dir:
        CMPI r3, 0
        BNE  sd_1
        DEC  r2
        RET
sd_1:   CMPI r3, 1
        BNE  sd_2
        INC  r1
        ANDI r1, r1, 15
        RET
sd_2:   CMPI r3, 2
        BNE  sd_3
        INC  r2
        RET
sd_3:   DEC  r1
        ANDI r1, r1, 15
        RET

get_tile:
        SLLI r4, r2, 4
        OR   r4, r4, r1
        LW   r3, 0(r4)
        RET

; fill_rect: fast VID_X auto-increment fill (supports W=2, 4, 6 cleanly!)
fill_rect:
        LI   r4, ST_BASE
        LW   r2, S_TMP2(r4)     ; cur y
        LW   r5, S_TMP4(r4)     ; rows left
        LW   r1, S_TMP1(r4)     ; x0
        LW   r3, S_TMP3(r4)     ; width (2, 4, or 6)
        LW   r4, S_TMP5(r4)     ; color6
        CMPI r3, 6
        BEQ  fr_w6
        CMPI r3, 4
        BEQ  fr_w4
fr_w2:  SW   r2, VID_Y(r6)
        SW   r1, VID_X(r6)
        SW   r4, VID_PLOT(r6)
        SW   r4, VID_PLOT(r6)
        INC  r2
        DEC  r5
        BNE  fr_w2
        RET
fr_w4:  SW   r2, VID_Y(r6)
        SW   r1, VID_X(r6)
        SW   r4, VID_PLOT(r6)
        SW   r4, VID_PLOT(r6)
        SW   r4, VID_PLOT(r6)
        SW   r4, VID_PLOT(r6)
        INC  r2
        DEC  r5
        BNE  fr_w4
        RET
fr_w6:  SW   r2, VID_Y(r6)
        SW   r1, VID_X(r6)
        SW   r4, VID_PLOT(r6)
        SW   r4, VID_PLOT(r6)
        SW   r4, VID_PLOT(r6)
        SW   r4, VID_PLOT(r6)
        SW   r4, VID_PLOT(r6)
        SW   r4, VID_PLOT(r6)
        INC  r2
        DEC  r5
        BNE  fr_w6
        RET

erase_and_restore_tile:
        LI   r4, ST_BASE
        SW   r7, S_RET2(r4)
        SLLI r3, r1, 3
        ADDI r5, r3, 1
        SW   r5, S_TMP1(r4)
        SLLI r5, r2, 3
        INC  r5
        SW   r5, S_TMP2(r4)
        ADDI r5, r0, 6
        SW   r5, S_TMP3(r4)
        SW   r5, S_TMP4(r4)
        SW   r0, S_TMP5(r4)
        CALL fill_rect
        LI   r4, ST_BASE
        LW   r1, S_TMP1(r4)
        DEC  r1
        SRLI r1, r1, 3
        LW   r2, S_TMP2(r4)
        DEC  r2
        SRLI r2, r2, 3
        CALL get_tile
        LI   r4, ST_BASE
        CMPI r3, 2
        BNE  ert_3
        SLLI r1, r1, 3
        ADDI r1, r1, 3
        SW   r1, S_TMP1(r4)
        SLLI r2, r2, 3
        ADDI r2, r2, 3
        SW   r2, S_TMP2(r4)
        ADDI r1, r0, 2
        SW   r1, S_TMP3(r4)
        SW   r1, S_TMP4(r4)
        LI   r1, C_PELLET
        SW   r1, S_TMP5(r4)
        CALL fill_rect
        J    ert_done
ert_3:  CMPI r3, 3
        BNE  ert_4
        SLLI r1, r1, 3
        ADDI r1, r1, 2
        SW   r1, S_TMP1(r4)
        SLLI r2, r2, 3
        ADDI r2, r2, 2
        SW   r2, S_TMP2(r4)
        ADDI r1, r0, 4
        SW   r1, S_TMP3(r4)
        SW   r1, S_TMP4(r4)
        LI   r1, C_WHITE
        SW   r1, S_TMP5(r4)
        CALL fill_rect
        J    ert_done
ert_4:  CMPI r3, 4
        BNE  ert_done
        SLLI r1, r1, 3
        INC  r1
        SW   r1, S_TMP1(r4)
        SLLI r2, r2, 3
        ADDI r2, r2, 3
        SW   r2, S_TMP2(r4)
        ADDI r1, r0, 6
        SW   r1, S_TMP3(r4)
        ADDI r1, r0, 1
        SW   r1, S_TMP4(r4)
        LI   r1, C_PINK
        SW   r1, S_TMP5(r4)
        CALL fill_rect
ert_done:
        LI   r4, ST_BASE
        LW   r7, S_RET2(r4)
        RET

draw_sprite:
        LI   r4, ST_BASE
        SW   r7, S_RET2(r4)
        SW   r5, S_TMP4(r4)     ; save sprite mode (0=Pac, 1=Ghost, 2=Eaten eyes)
        SLLI r1, r1, 3
        INC  r1
        SW   r1, S_TMP1(r4)
        SLLI r2, r2, 3
        INC  r2
        SW   r2, S_TMP2(r4)
        CMPI r5, 2
        BEQ  ds_eyes
        ; Fast unrolled 6x6 rounded sprite via VID_X auto-increment (~52 cycles total!)
        ; Row 0: (x0+1 .. x0+4) -> 4 pixels (rounded top corners!)
        SW   r2, VID_Y(r6)
        ADDI r5, r1, 1
        SW   r5, VID_X(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        ; Rows 1..4: full 6 pixels (x0 .. x0+5)
        ADDI r5, r0, 4
ds_mid: INC  r2
        SW   r2, VID_Y(r6)
        SW   r1, VID_X(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        DEC  r5
        BNE  ds_mid
        ; Row 5: Pac-Man (4 rounded px) vs Ghost (6 flat/scalloped px + white eyes!)
        INC  r2
        SW   r2, VID_Y(r6)
        LW   r5, S_TMP4(r4)     ; restore sprite mode!
        CMPI r5, 0
        BNE  ds_gbot
        ADDI r5, r1, 1
        SW   r5, VID_X(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        J    ds_ret
ds_gbot:
        SW   r1, VID_X(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r0, VID_PLOT(r6)   ; scalloped ghost skirt notch
        SW   r0, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
ds_eyes:
        LI   r4, ST_BASE
        LW   r1, S_TMP1(r4)
        LW   r2, S_TMP2(r4)
        ADDI r2, r2, 2
        SW   r2, VID_Y(r6)
        LI   r3, C_WHITE
        INC  r1
        SW   r1, VID_X(r6)
        SW   r3, VID_PLOT(r6)
        ADDI r1, r1, 3
        SW   r1, VID_X(r6)
        SW   r3, VID_PLOT(r6)
ds_ret: LI   r4, ST_BASE
        LW   r7, S_RET2(r4)
        RET

; =====================================================================================
; 4-GHOST AI (Blinky, Pinky, Inky, Clyde) — staggered 1 ghost/tick for 7x faster response!
; =====================================================================================
update_ghosts:
        LI   r4, ST_BASE
        LW   r1, S_GTURN(r4)    ; active ghost this tick (0..3)
        SW   r1, S_GIDX(r4)
        INC  r1
        ANDI r1, r1, 3
        SW   r1, S_GTURN(r4)    ; advance round-robin turn for next tick
ug_loop:
        LI   r4, ST_BASE
        LW   r1, S_GIDX(r4)
        SLLI r1, r1, 3
        LI   r2, GH0_BASE
        ADD  r2, r2, r1
        SW   r2, S_CURB(r4)
        LW   r1, 0(r2)
        LW   r2, 1(r2)
        CALL erase_and_restore_tile

        LI   r4, ST_BASE
        LW   r5, S_CURB(r4)
        LW   r1, 3(r5)
        CMPI r1, 1
        BNE  ug_not_fr
        ; FRIGHTENED: hardware LFSR (0xFF08) pseudo-random legal non-reverse turn
        LW   r3, LFSR(r6)
        ANDI r3, r3, 3
        ADDI r1, r0, 4
        SW   r1, S_TMP4(r4)
        SW   r3, S_BDIR(r4)
ug_frl: LI   r4, ST_BASE
        LW   r5, S_CURB(r4)
        LW   r3, S_BDIR(r4)
        LW   r1, 2(r5)
        ADDI r2, r0, 2
        XOR  r1, r1, r2
        CMP  r3, r1
        BEQ  ug_frnx
        LW   r1, 0(r5)
        LW   r2, 1(r5)
        CALL g_step_dir
        CALL g_get_tile
        CMPI r3, 1
        BEQ  ug_frnx
        CMPI r3, 4
        BNE  ug_fr_ok
        LW   r2, 1(r5)
        CMPI r2, 7
        BNE  ug_frnx
ug_fr_ok:
        LI   r4, ST_BASE
        LW   r3, S_BDIR(r4)
        J    ug_commit
ug_frnx:
        LI   r4, ST_BASE
        LW   r3, S_BDIR(r4)
        INC  r3
        ANDI r3, r3, 3
        SW   r3, S_BDIR(r4)
        LW   r1, S_TMP4(r4)
        DEC  r1
        SW   r1, S_TMP4(r4)
        BNE  ug_frl
        LW   r5, S_CURB(r4)
        LW   r3, 2(r5)
        ADDI r1, r0, 2
        XOR  r3, r3, r1
        J    ug_commit

ug_not_fr:
        CMPI r1, 2              ; Eaten -> return to ghost house (7, 7)
        BNE  ug_norm
        ADDI r1, r0, 7
        SW   r1, S_TX(r4)
        SW   r1, S_TY(r4)
        J    ug_seek

ug_norm:
        LW   r2, 1(r5)
        CMPI r2, 7
        BNE  ug_mode
        LW   r1, 0(r5)
        CMPI r1, 6
        BLT  ug_mode
        CMPI r1, 9
        BGT  ug_mode
        ADDI r1, r0, 7
        SW   r1, S_TX(r4)
        ADDI r1, r0, 5
        SW   r1, S_TY(r4)
        J    ug_seek

ug_mode:
        LW   r1, S_MODE(r4)
        CMPI r1, 20
        BGE  ug_chase
ug_scat:
        LW   r1, 5(r5)
        LW   r2, 6(r5)
        SW   r1, S_TX(r4)
        SW   r2, S_TY(r4)
        J    ug_seek

ug_chase:
        LW   r3, S_GIDX(r4)
        LI   r5, PAC_BASE
        LW   r1, 0(r5)
        LW   r2, 1(r5)
        CMPI r3, 0              ; Blinky: direct chase
        BNE  ug_pinky
        SW   r1, S_TX(r4)
        SW   r2, S_TY(r4)
        J    ug_seek

ug_pinky:
        CMPI r3, 1              ; Pinky: 4 tiles ahead
        BNE  ug_inky
        LW   r3, 2(r5)
        CALL g_step_dir
        CALL g_step_dir
        CALL g_step_dir
        CALL g_step_dir
        LI   r4, ST_BASE
        SW   r1, S_TX(r4)
        SW   r2, S_TY(r4)
        J    ug_seek

ug_inky:
        CMPI r3, 2              ; Inky: Blinky-reflected flank
        BNE  ug_clyde
        LW   r3, 2(r5)
        CALL g_step_dir
        CALL g_step_dir
        SLLI r1, r1, 1
        SLLI r2, r2, 1
        LI   r5, GH0_BASE
        LW   r3, 0(r5)
        SUB  r1, r1, r3
        LW   r3, 1(r5)
        SUB  r2, r2, r3
        LI   r4, ST_BASE
        SW   r1, S_TX(r4)
        SW   r2, S_TY(r4)
        J    ug_seek

ug_clyde:
        ; Clyde: chase if Manhattan dist > 6, else scatter corner
        LW   r5, S_CURB(r4)
        LW   r3, 0(r5)
        SUB  r3, r3, r1
        CMP  r3, r0
        BGE  cy_ax
        NEG  r3, r3
cy_ax:  LW   r5, 1(r5)
        SUB  r5, r5, r2
        CMP  r5, r0
        BGE  cy_ay
        NEG  r5, r5
cy_ay:  ADD  r3, r3, r5
        CMPI r3, 6
        BGT  cy_ch
        LW   r5, S_CURB(r4)
        J    ug_scat
cy_ch:  SW   r1, S_TX(r4)
        SW   r2, S_TY(r4)


        J    ug_seek
g_step_dir:
        CMPI r3, 0
        BNE  gsd_1
        DEC  r2
        RET
gsd_1:  CMPI r3, 1
        BNE  gsd_2
        INC  r1
        ANDI r1, r1, 15
        RET
gsd_2:  CMPI r3, 2
        BNE  gsd_3
        INC  r2
        RET
gsd_3:  DEC  r1
        ANDI r1, r1, 15
        RET
g_get_tile:
        SLLI r4, r2, 4
        OR   r4, r4, r1
        LW   r3, 0(r4)
        RET

ug_seek:
        LI   r4, ST_BASE
        LI   r1, 0x0FFF
        SW   r1, S_BDIST(r4)
        LW   r5, S_CURB(r4)
        LW   r1, 2(r5)
        ADDI r2, r0, 2
        XOR  r1, r1, r2
        SW   r1, S_BDIR(r4)
        SW   r0, S_TMP4(r4)
us_l:   LI   r4, ST_BASE
        LW   r5, S_CURB(r4)
        LW   r3, S_TMP4(r4)
        LW   r1, 2(r5)
        ADDI r2, r0, 2
        XOR  r1, r1, r2
        CMP  r3, r1
        BEQ  us_nx
        LW   r1, 0(r5)
        LW   r2, 1(r5)
        CALL g_step_dir
        CALL g_get_tile
        CMPI r3, 1
        BEQ  us_nx
        CMPI r3, 4
        BNE  us_dist
        LW   r4, 3(r5)
        CMPI r4, 2
        BEQ  us_dist
        LW   r4, 1(r5)
        CMPI r4, 7
        BNE  us_nx
us_dist:
        LI   r4, ST_BASE
        LW   r3, S_TX(r4)
        SUB  r3, r1, r3
        CMP  r3, r0
        BGE  us_ax
        NEG  r3, r3
us_ax:  LW   r5, S_TY(r4)
        SUB  r5, r2, r5
        CMP  r5, r0
        BGE  us_ay
        NEG  r5, r5
us_ay:  ADD  r3, r3, r5
        LW   r5, S_BDIST(r4)
        CMP  r3, r5
        BGE  us_nx
        SW   r3, S_BDIST(r4)
        LW   r3, S_TMP4(r4)
        SW   r3, S_BDIR(r4)
us_nx:  LI   r4, ST_BASE
        LW   r1, S_TMP4(r4)
        INC  r1
        SW   r1, S_TMP4(r4)
        CMPI r1, 4
        BLT  us_l
        LW   r3, S_BDIR(r4)

ug_commit:
        LI   r4, ST_BASE
        LW   r5, S_CURB(r4)
        SW   r3, 2(r5)
        LW   r1, 0(r5)
        LW   r2, 1(r5)
        CALL g_step_dir
        SW   r1, 0(r5)
        SW   r2, 1(r5)
        LW   r3, 3(r5)
        CMPI r3, 2
        BNE  ug_draw
        CMPI r1, 7
        BNE  ug_draw
        CMPI r2, 7
        BNE  ug_draw
        SW   r0, 3(r5)
        CLR  r3
ug_draw:
        LW   r4, 4(r5)
        ADDI r5, r0, 1
        CMPI r3, 1
        BNE  ug_d2
        LI   r4, C_BLUE
        J    ug_dgo
ug_d2:  CMPI r3, 2
        BNE  ug_dgo
        ADDI r5, r0, 2
ug_dgo: MOV  r3, r4
        LI   r7, after_ghosts
        LI   r4, draw_sprite
        JR   r4                 ; tail-call draw_sprite -> returns directly to after_ghosts!

; =====================================================================================
; MAZE INITIALIZATION & ONE-TIME RENDER (1-cycle VID_RST + neon blue walls + pellets)
; =====================================================================================
init_maze:
        SW   r0, VID_RST(r6)    ; 1-cycle clear of all 16,384 pixels!
        ADDI r2, r0, 0
        LI   r1, 0xFFFF
        CALL fill_row
        ADDI r2, r0, 1
        LI   r1, 0x8181
        CALL fill_row
        ADDI r2, r0, 2
        LI   r1, 0xB5AD
        CALL fill_row
        ADDI r2, r0, 3
        LI   r1, 0x8001
        CALL fill_row
        ADDI r2, r0, 4
        LI   r1, 0xB7ED
        CALL fill_row
        ADDI r2, r0, 5
        LI   r1, 0x8001
        CALL fill_row
        ADDI r2, r0, 6
        LI   r1, 0xF66F
        CALL fill_row
        ADDI r2, r0, 7
        LI   r1, 0x0420
        CALL fill_row
        ADDI r2, r0, 8
        LI   r1, 0xF7EF
        CALL fill_row
        ADDI r2, r0, 9
        LI   r1, 0x8001
        CALL fill_row
        ADDI r2, r0, 10
        LI   r1, 0xB7ED
        CALL fill_row
        ADDI r2, r0, 11
        LI   r1, 0x9009
        CALL fill_row
        ADDI r2, r0, 12
        LI   r1, 0x85A1
        CALL fill_row
        ADDI r2, r0, 13
        LI   r1, 0xB5AD
        CALL fill_row
        ADDI r2, r0, 14
        LI   r1, 0x8001
        CALL fill_row
        ADDI r2, r0, 15
        LI   r1, 0xFFFF
        CALL fill_row

        ; 4 corner power pellets (3)
        ADDI r1, r0, 3
        LI   r2, 0x0011
        SW   r1, 0(r2)
        LI   r2, 0x001E
        SW   r1, 0(r2)
        LI   r2, 0x00E1
        SW   r1, 0(r2)
        LI   r2, 0x00EE
        SW   r1, 0(r2)
        ; Ghost house gate (4) at (7, 6) & (8, 6)
        ADDI r1, r0, 4
        LI   r2, 0x0067
        SW   r1, 0(r2)
        SW   r1, 1(r2)
        ; Clear tunnel (row 7: 0..3, 12..15), ghost house (row 7: 6..9), Pac spawn (7..8, 11)
        LI   r2, 0x0070
        SW   r0, 0(r2)
        SW   r0, 1(r2)
        SW   r0, 2(r2)
        SW   r0, 3(r2)
        SW   r0, 6(r2)
        SW   r0, 7(r2)
        SW   r0, 8(r2)
        SW   r0, 9(r2)
        SW   r0, 12(r2)
        SW   r0, 13(r2)
        SW   r0, 14(r2)
        SW   r0, 15(r2)
        LI   r2, 0x00B7
        SW   r0, 0(r2)
        SW   r0, 1(r2)

        ; Render entire 16x16 maze onto 128x128 display wall
        CLR  r2
dm_y:   CLR  r1
dm_x:   SLLI r4, r2, 4
        OR   r4, r4, r1
        LW   r3, 0(r4)
        CMP  r3, r0
        BEQ  dm_nx
        LI   r4, ST_BASE
        SW   r1, S_GIDX(r4)
        SW   r2, S_TX(r4)
        CMPI r3, 1
        BNE  dm_nonw
        CALL draw_wall_tile
        J    dm_rst
dm_nonw:
        CALL draw_item_tile
dm_rst: LI   r4, ST_BASE
        LW   r1, S_GIDX(r4)
        LW   r2, S_TX(r4)
dm_nx:  INC  r1
        CMPI r1, 16
        BLT  dm_x
        INC  r2
        CMPI r2, 16
        BLT  dm_y
        LI   r1, after_maze
        JR   r1

fill_row:
        SLLI r3, r2, 4
        ADDI r5, r0, 16
frw_l:  ANDI r4, r1, 1
        BEQ  frw_p
        ADDI r4, r0, 1
        J    frw_s
frw_p:  ADDI r4, r0, 2
frw_s:  SW   r4, 0(r3)
        SRLI r1, r1, 1
        INC  r3
        DEC  r5
        BNE  frw_l
        RET

draw_wall_tile:
        SLLI r1, r1, 3
        INC  r1                 ; x0 = tx*8 + 1
        SLLI r2, r2, 3
        INC  r2                 ; y0 = ty*8 + 1
        ADDI r3, r0, C_BLUE
        ; Top bar (6 px via VID_X auto-increment -> 8 cycles!)
        SW   r2, VID_Y(r6)
        SW   r1, VID_X(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        ; Bottom bar (6 px via VID_X auto-increment -> 9 cycles!)
        ADDI r4, r2, 5
        SW   r4, VID_Y(r6)
        SW   r1, VID_X(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        ; Left & right vertical edges (4 rows x 2 px)
        INC  r2
        ADDI r5, r0, 4
        ADDI r4, r1, 5
dwt_s:  SW   r2, VID_Y(r6)
        SW   r1, VID_X(r6)
        SW   r3, VID_PLOT(r6)
        SW   r4, VID_X(r6)
        SW   r3, VID_PLOT(r6)
        INC  r2
        DEC  r5
        BNE  dwt_s
        RET

draw_item_tile:
        SLLI r1, r1, 3
        SLLI r2, r2, 3
        CMPI r3, 2
        BNE  dit_3
        ADDI r1, r1, 3
        ADDI r2, r2, 3
        LI   r3, C_PELLET
        SW   r2, VID_Y(r6)
        SW   r1, VID_X(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        INC  r2
        SW   r2, VID_Y(r6)
        SW   r1, VID_X(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        RET
dit_3:  CMPI r3, 3
        BNE  dit_4
        ADDI r1, r1, 2
        ADDI r2, r2, 2
        LI   r3, C_WHITE
        ADDI r5, r0, 4
dit_py: SW   r2, VID_Y(r6)
        SW   r1, VID_X(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        INC  r2
        DEC  r5
        BNE  dit_py
        RET
dit_4:  INC  r1
        ADDI r2, r2, 3
        SW   r2, VID_Y(r6)
        SW   r1, VID_X(r6)
        LI   r3, C_PINK
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        SW   r3, VID_PLOT(r6)
        RET
