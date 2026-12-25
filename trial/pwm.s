; PWM for a 4-wire fan: 25 kHz on an open-drain pin, as Intel's fan specification asks. Queue: high time in clocks, 0 to P.
; A new value counts from the next whole period on, so no period is ever cut or stretched. 0 and P hold the pin still.
; Before the first value the pin is released, which means full speed.
.equ P 2400                             ; 60 MHz / 25 kHz
.equ MIN 8                              ; shortest pulse: the time of two instructions
.pin fan uio0
.thread 0
        cfg od, 1
        pin fan=1
        cfg phase, 8
        cfg period, P                   ; never runs out: every edge loads the timer for the next one
new:    pop r1                          ; r1 clocks at level r3, then r2 clocks at level r4
        mov r3, 1
        mov r4, 0
        cmp r1, MIN
        jge a
        mov r3, 0                       ; 0 %: low twice
        mov r1, P // 2
a:      cmp r1, P - MIN + 1
        jlt b
        mov r4, 1                       ; 100 %: high twice
        mov r1, P // 2
b:      mov r2, P
        sub r2, r1
period: cfg phase, r1                   ; waits until the edge before it has left
        pin.t fan=out(r3), phase
        cfg phase, r2
        pin.t fan=out(r4), phase
        jq new                          ; a new value is worked out while this period runs
        jmp period
