; Modbus RTU, 115200 8E1, live: forces the value written to register REG of unit UNIT (function 6).
; Each bit leaves half a bit after it arrives. Parity and CRC-16 are corrected on the way.
.equ UNIT 0x11
.equ REG 1
.equ VAL 0x00FF
.equ RXP 8              ; ui3
.equ TXP 8              ; uo2
.equ GAP 45000          ; 750 us of silence ends a frame
.thread 0
        cfg l0.cmd, 10          ; drop whatever the lane was doing, clear its flags
        cfg l0.mode, 0
        cfg l0.pins, RXP | TXP<<4
        cfg l0.per, 520
        cfg l0.pfrac, 213
        cfg l0.gap, GAP
        cfg l0.sof, 0
        cfg l0.polyl, 0
        cfg l0.polyh, 0x8005
        cfg l0.width, 16
        cfg l0.lag, 0
        cfg l0.mode, 1 | 2 | 0x20 | 0x40 | 0x200 | 8<<10
frame:  jal r6, get
        cmp r0, UNIT
        jnz skip
        jal r6, get
        cmp r0, 6
        jnz skip
        jal r6, get
        mov r1, r0
        jal r6, get
        shl r1, 8
        or r1, r0
        cmp r1, REG
        jnz skip
        cfg l0.epos, 32
        cfg l0.edat, 0xFF00 | VAL>>8
        cfg l0.epos, 40
        cfg l0.edat, 0xFF00 | VAL&255
        cfg l0.fpos, 48         ; the CRC follows the value
skip:   jal r6, get
        jmp skip
get:    lget r0, 0
        tst r0, 0x8000
        jnz eof
        jr r6
eof:    jact0 eof
        get r1, l0.stat
        push host, r1
        cfg l0.cmd, 2
        jmp frame
