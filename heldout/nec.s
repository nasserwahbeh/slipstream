; NEC infrared transmitter with its 38 kHz carrier. Queue {address, command}; the inverted bytes are added here.
.equ H 789              ; half a carrier period in clocks
.equ F 121
.pin ir uo2
.thread 0
        pin ir=0
        cfg phase, 8
        cfg frac, F
        cfg period, H
n:      pop r0
        mov r5, r0              ; address, then its inverse
        shr r5, 8
        mov r1, r5
        xor r1, 0xFF
        shl r1, 8
        or r5, r1
        and r0, 0xFF
        mov r1, r0
        xor r1, 0xFF
        shl r1, 8
        or r0, r1
        trst
        mov r2, 342             ; 9 ms mark
        mov r3, 171*2           ; 4.5 ms space
        jal r6, pulse
        mov r4, r5
        jal r7, word
        mov r4, r0
        jal r7, word
        mov r2, 21
        mov r3, 100
        jal r6, pulse
        jmp n
word:   mov r1, 16
wb:     mov r2, 21              ; 562.5 us mark
        mov r3, 43              ; 562.5 us space for a 0
        tst r4, 1
        jz z
        mov r3, 128             ; 1687.5 us for a 1
z:      jal r6, pulse
        shr r4, 1
        sub r1, 1
        jnz wb
        jr r7
; r2 carrier cycles on, then r3 half periods off
pulse:  pin.t ir=1
        pin.t ir=0
        sub r2, 1
        jnz pulse
off:    nop.t
        sub r3, 1
        jnz off
        jr r6
