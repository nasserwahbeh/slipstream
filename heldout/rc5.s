; RC5 infrared transmitter, 36 kHz carrier. Queue the 14 bits of a frame, first bit in bit 13. A 1 is space then mark.
.equ H 833
.equ F 85
.pin ir uo2
.thread 0
        pin ir=0
        cfg phase, 8
        cfg frac, F
        cfg period, H
n:      pop r0
        shl r0, 2
        mov r1, 14
        trst
b:      rcl r0
        jc one
        jal r6, mark
        jal r6, space
        jmp nx
one:    jal r6, space
        jal r6, mark
nx:     sub r1, 1
        jnz b
        jmp n
mark:   lc 32                   ; 889 us = 32 carrier cycles
m:      pin.t ir=1
        pin.t ir=0, loop m
        jr r6
space:  lc 64
s:      nop.t
        djnz s
        jr r6
