; WS2812 LEDs: queue words of colour data, most significant bit first. 1.25 us per bit in three ticks.
.pin d uo2
.thread 0
        pin d=0
        cfg phase, 25
        cfg period, 25
        trst
        nop.t
next:   pop r0
        trst
more:   lc 16
bit:    pin.t d=1
        pin.t d=out(r0), msb, sh
        pin.t d=0, loop bit
        jq go                   ; next word already here: keep the rhythm
        jmp next
go:     pop r0
        jmp more
