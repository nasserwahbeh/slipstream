; I2C controller with clock stretching. One queued word per byte:
;   bits 7:0 data (0xFF to read), 8 START first, 9 STOP after, 11 level of the 9th bit (1 = release)
; Reply: bits 8:1 the byte seen on the wire, bit 0 the 9th bit (0 = ACK).
.equ T 30               ; a bit is 3T low + 2T high: 30 gives 400 kHz, 120 gives 100 kHz
.pin sda uio0
.pin scl uio1
.thread 0
        cfg od, 3
        pin sda=1, scl=1
        cfg phase, T
        cfg period, T
cmd:    pop r0
        tst r0, 0x100
        jz body
        trst                    ; START, also a repeated one
        pin.t sda=1
        nop.t
        pin.t scl=1
        wait scl, 1
        trst
        nop.t
        nop.t
        pin.t sda=0
        nop.t
        nop.t                   ; one tick more than the minimum hold
        pin.t scl=0
body:   mov r2, r0
        shl r2, 8
        tst r0, 0x800
        jz go
        or r2, 0x80
go:     mov r3, 0
        lc 9
        trst
bit:    pin.t sda=out(r2), msb, sh
        nop.t
        pin.t scl=1
        wait scl, 1             ; a target may hold the clock low
        trst
        pin.t sda=in(r3), msb
        pin.t scl=0
        djnz bit
        push host, r3
        tst r0, 0x200
        jz cmd
        pin.t sda=0             ; STOP
        nop.t
        pin.t scl=1
        wait scl, 1
        trst
        nop.t
        pin.t sda=1
        nop.t
        nop.t
        nop.t
        jmp cmd
