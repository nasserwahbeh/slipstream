; A first program: for every word in the queue, that many pulses on uo2, each 1 us long.
.pin led uo2
.thread 0
        cfg phase, 8            ; the first tick comes 8 clocks after trst,
        cfg period, 60          ; the next ones every 60 clocks: 1 us
next:   pop r0                  ; a word from the host, for example 3
        trst                    ; start the ticks
pulse:  pin.t led=1             ; .t waits for the next tick
        pin.t led=0
        sub r0, 1
        jnz pulse
        push host, r0           ; tell the host that it is done
        jmp next
