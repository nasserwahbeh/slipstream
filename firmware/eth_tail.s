; Rewrite any 10 Mbit/s Ethernet frame without knowing its length. The lane holds the last 38 bits, so when the
; frame ends the FCS is still inside and can be corrected. The output runs on the chip's own clock.
.equ WHERE 20
.equ VAL 0x5A
.thread 0
        cfg l0.cmd, 10          ; drop whatever the lane was doing, clear its flags
        cfg l0.mode, 0
        cfg l0.pins, 8 | 8<<4 | 9<<8 | 1<<12
        cfg l0.per, 6
        cfg l0.sof, 0xFFAB
        cfg l0.polyl, 0x1DB7
        cfg l0.polyh, 0x04C1
        cfg l0.width, 32
        cfg l0.lag, 38
        cfg l0.mode, 1 | 4 | 8 | 0x20 | 0x40    ; retime, tail, tap, drive
frame:  cfg l0.epos, WHERE*8
        cfg l0.edat, 0xFF00 | VAL
w1:     lget r0, 0
        tst r0, 0x8000
        jz w1
w2:     jact0 w2
        get r1, l0.stat
        push host, r1
        cfg l0.cmd, 2
        jmp frame
