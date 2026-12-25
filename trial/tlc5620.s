; TLC5620, a DAC with four channels. The controller, at the data sheet's highest clock rate, 1 MHz.
; Queue: the command in bits 10-0, {channel [2], gain x2 [1], value [8]}, sent from the top bit on. With bit 15 set, a pulse on LDAC
; follows, which moves all four outputs at once to the values loaded so far.
.pin clk uo2
.pin data uo3
.pin load uo4
.pin ldac uo5
.thread 0
        pin load=1, ldac=1
        pin clk=0, data=0
        cfg phase, 30
        cfg period, 30                  ; half a clock period
next:   pop r0
        mov r1, r0
        shl r1, 5                       ; first bit to the top
        trst
        lc 11
bit:    pin.t clk=1, data=out(r1), msb, sh
        pin.t clk=0, loop bit           ; the DAC takes the bit here, 500 ns after it changed
        pin.t load=0
        pin.t load=1
        tst r0, 0x8000
        jz next
        pin.t ldac=0
        pin.t ldac=1
        jmp next
