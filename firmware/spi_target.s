; SPI target, mode 0, 8 bits. Replies with the next queued byte, reports the byte it received.
.pin sck ui3
.pin mosi ui4
.pin cs ui5
.pin miso uo2
.thread 0
        pin miso=0
next:   pop r0
        swap r0
        wait cs, 1
        cfg evt, sck            ; e = rising, n = falling; clears old edges
        wait cs, 0
        pin miso=out(r0), msb
        lc 8
bit:    pin.e mosi=in(r0), msb
        pin.n miso=out(r0), msb, loop bit
        and r0, 0xFF
        push host, r0
        jmp next
