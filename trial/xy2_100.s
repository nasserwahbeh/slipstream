; XY2-100, controller of a laser scan head with two axes: a 2 MHz clock that never stops, 20 bits a frame, 100,000 positions a second.
; Data memory: points (X, Y) in a ring of 256 from address 0 on, and the head's status words in a ring of 256 from address 512 on.
; Queue: address of the last point that is ready. The program runs up to it, then repeats it. Word 1023: address of the point being sent.
.pin clk uio0
.pin sync uio1
.pin x uio2
.pin y uio3
.pin stat uio4
.thread 0
        pin x=0, y=0
        pin sync=0                      ; as if a frame had just ended
        pin clk=0
        mov r2, 0                       ; parity of X so far, in bit 15
        mov r3, 0                       ; and of Y
        mov r5, 1023
        mov r6, 510                     ; the point before the first
        cfg phase, 40
        cfg period, 15                  ; half a clock period
        pop r7
        trst
frame:  jq more
go:     pin.t clk=1, x=0                ; data changes with the rising edge, the head takes it at the falling edge
        cmp r6, r7
        pin sync=1, y=0
        pin.t clk=0                     ; control bits 0 0 1: a position of 16 bits follows
        jz same                         ; nothing new
        add r6, 2
        and r6, 511
same:   pin.t clk=1
        ld r0, [r6]
        pin.t clk=0
        ld r1, [r6+1]
        st [r5], r6
        pin.t clk=1, x=1
        pin y=1
        lc 16
        pin.t clk=0
bit:    pin.t clk=1, x=out(r0), msb, sh
        crc r2, 0x8000                  ; adds the bit just sent to the parity
        pin y=out(r1), msb, sh
        crc r3, 0x8000
        pin.t clk=0, loop bit
        pin.t clk=1, x=outn(r2), msb, sh        ; even parity, inverted because one control bit is 1. The shift clears r2
        pin sync=0, y=outn(r3), msb, sh         ; marks the last bit
        pin.t clk=0
        jmp frame
more:   pop r7
        jmp go
.thread 1                               ; the status follows half a clock behind the frame: 1 1, sixteen bits, 0 0
        cfg evt, clk
        mov r6, 512
word:   nop.e                           ; this rising edge still belongs to the word before
        lc 18
rx:     pin.e stat=in(r0), msb, loop rx ; the two ones drop out at the top
        st [r6], r0
        add r6, 1
        and r6, 767
        nop.e
        jmp word
