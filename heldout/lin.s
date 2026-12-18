; LIN commander, 19200 baud, for an external transceiver. Queue to thread 0: {number of reply bytes [11:8], identifier}.
; It sends break, sync and the protected identifier. Thread 1 collects the reply: data bytes go to the host, then 1 if the
; enhanced checksum is right, else 0.
.pin tx uo2
.pin rx ui3
.equ P 3125
.thread 0
        pin tx=1
        cfg phase, 8
        cfg period, P
n:      pop r0
        mov r1, r0              ; P0 = i0^i1^i2^i4, P1 = not (i1^i3^i4^i5)
        mov r2, r0
        shr r2, 1
        xor r1, r2
        shr r2, 1
        xor r1, r2
        shr r2, 2
        xor r1, r2
        and r1, 1
        mov r2, r0
        shr r2, 1
        mov r3, r2
        shr r2, 2
        xor r3, r2
        shr r2, 1
        xor r3, r2
        shr r2, 1
        xor r3, r2
        xor r3, 1
        and r3, 1
        shl r1, 6
        shl r3, 7
        mov r4, r0
        and r4, 0x3F
        or r4, r1
        or r4, r3
        trst
        pin.t tx=0              ; break: 14 bits
        lc 13
b:      nop.t
        djnz b
        pin.t tx=1              ; delimiter
        nop.t
        mov r5, 0x55
        jal r6, byte
        mov r5, r4
        jal r6, byte
        shr r0, 8
        shl r0, 8
        or r0, r4
        push t1, r0
        jmp n
byte:   pin.t tx=0
        lc 8
bb:     pin.t tx=out(r5), sh, loop bb
        pin.t tx=1
        nop.t
        jr r6
.thread 1
        cfg phase, P + P//2
        cfg evt, rx | 0x10
        cfg period, P
w:      pop r7
        mov r3, r7              ; checksum starts with the protected identifier
        and r3, 0xFF
        shr r7, 8
        clr
more:   jal r6, get
        add r3, r0
        jal r5, fold
        push host, r0
        sub r7, 1
        jnz more
        jal r6, get
        add r3, r0
        mov r1, 0
        cmp r3, 0xFF
        jnz no
        mov r1, 1
no:     push host, r1
        jmp w
fold:   cmp r3, 0x100
        jlt ok
        sub r3, 0xFF
ok:     jr r5
get:    nop.e phase
        lc 8
g:      pin.t rx=in(r0), loop g
        pin.t rx=in(r1)
        shr r0, 8
        clr
        jr r6
