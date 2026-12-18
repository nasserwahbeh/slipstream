; JTAG: each job is two queued words, TMS bits then TDI bits, 16 clocks, first bit in bit 0. TDO comes back the same way.
.pin tck uo2
.pin tms uo3
.pin tdi uo4
.pin tdo ui3
.thread 0
        pin tck=0, tms=1
        cfg phase, 12
        cfg period, 12          ; 2.5 MHz
job:    pop r0
        pop r1
        lc 16
        trst
b:      pin.t tms=out(r0), tck=0, sh
        pin tdi=out(r1), sh
        pin.t tdo=in(r2), tck=1
        djnz b
        pin.t tck=0
        push host, r2
        jmp job
