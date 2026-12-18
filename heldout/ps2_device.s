; PS/2 keyboard side. Queue a byte to send it to the host computer. If the host holds the clock low, the byte is
; abandoned and sent again from the start once the clock is free.
.pin dat uio0
.pin clk uio1
.equ Q 1200             ; a quarter of the 12.5 kHz clock
.thread 0
        cfg od, 3
        pin dat=1, clk=1
        cfg phase, Q
        cfg period, Q
n:      pop r0
        mov r1, r0              ; odd parity
        shr r1, 4
        xor r1, r0
        mov r2, r1
        shr r2, 2
        xor r1, r2
        mov r2, r1
        shr r2, 1
        xor r1, r2
        xor r1, 1
        and r1, 1
        shl r0, 1               ; start bit 0, data, parity, stop 1
        shl r1, 9
        or r0, r1
        or r0, 0x400
again:  mov r3, r0
        wait clk, 1
        trst
        lc 11
b:      pin.t dat=out(r3), sh   ; data changes while the clock is high
        nop
        jlo clk, again          ; inhibited
        pin.t clk=0
        nop.t
        pin.t clk=1
        djnz b
        pin.t dat=1
        nop.t
        nop.t
        nop.t
        jmp n
