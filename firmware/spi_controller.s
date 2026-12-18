; SPI controller, 8 bits, any mode. Each queued byte is one transfer; the reply goes to the host.
.equ CPOL 0
.equ CPHA 0
.equ HALF 8             ; clocks per half period: 60 MHz / 16 = 3.75 MHz
.pin sck uo2
.pin mosi uo3
.pin cs uo4
.pin miso ui3
.thread 0
        pin sck=CPOL, cs=1
        cfg phase, 8
        cfg period, HALF
next:   pop r0
        swap r0                 ; byte to the top, most significant bit first
        lc 8
        pin cs=0
        trst
bit:    pin.t mosi=out(r0), sck=CPOL^CPHA, msb
        pin.t miso=in(r0), sck=CPOL^CPHA^1, msb, loop bit
        pin.t sck=CPOL
        nop.t
        pin.t cs=1
        and r0, 0xFF
        push host, r0
        nop.t
        jmp next
