; ARM SWD read. Queue the 8-bit request (first bit in bit 0). Host gets ACK (1 = OK), then data low, data high, parity.
.pin clk uo2
.pin dio uio0
.equ H 12               ; 2.5 MHz
.thread 0
        pin clk=0, dio=1
        cfg phase, H
        cfg period, H
        trst
        lc 56                   ; line reset, then idle clocks
rst:    pin.t clk=0
        pin.t clk=1, loop rst
        lc 4
idl:    pin.t clk=0, dio=0
        pin.t clk=1, loop idl
        nop.t
job:    pin clk=0
        pop r0
        lc 8
        trst
req:    pin.t dio=out(r0), clk=0, sh
        pin.t clk=1, loop req
        pin.t clk=0, dio=z      ; turnaround
        pin.t clk=1
        mov r1, 0
        lc 3
ack:    pin.t clk=0
        pin.t dio=in(r1), clk=1, loop ack
        shr r1, 13
        push host, r1
        cmp r1, 1
        jnz turn
        lc 16
lo:     pin.t clk=0
        pin.t dio=in(r2), clk=1, loop lo
        push host, r2
        lc 16
hi:     pin.t clk=0
        pin.t dio=in(r2), clk=1, loop hi
        push host, r2
        pin.t clk=0
        pin.t dio=in(r2), clk=1
        shr r2, 15
        push host, r2
turn:   pin.t clk=0
        pin.t clk=1
        lc 8
t2:     pin.t clk=0, dio=0
        pin.t clk=1, loop t2
        nop.t
        jmp job
