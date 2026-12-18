; Self test for a first chip: firmware/uart.s with both ends on uio[0], so the chip hears itself through its own pad.
; Nothing needs to be wired.
.equ P 520              ; 60 MHz / 115200 = 520.83
.equ F 213
.pin tx uio0
.pin rx uio0
.thread 0
        pin tx=1
        cfg phase, 8
        cfg frac, F
        cfg period, P
send:   pop r0
        trst
        pin.t tx=0              ; start
        lc 8
bit:    pin.t tx=out(r0), sh, loop bit
        pin.t tx=1              ; stop
        nop.t
        jmp send
.thread 1
        cfg phase, P + P//2     ; from the start edge to the middle of bit 0
        cfg frac, F
        cfg evt, rx | 0x10      ; e = falling edge
        cfg period, P
recv:   nop.e phase
        lc 8
rbit:   pin.t rx=in(r0), loop rbit
        pin.t rx=in(r1)         ; stop bit, ends up in bit 15
        shr r0, 8
        and r1, 0x8000
        xor r1, 0x8000          ; framing error flag in bit 15
        or r0, r1
        push host, r0
        clr                     ; forget edges seen inside the byte
        jmp recv
