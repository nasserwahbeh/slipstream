; Step and direction for a stepper motor driver. Queue: number of steps, negative to go back. The speed rises evenly from rest to
; TOP and falls the same way. Host gets the number of steps when a move is over.
; A motor that starts from rest has done m steps after T(m) = sqrt(2 m / ACC). The chip works out T first and keeps it in data
; memory. Between two steps it then waits T(m+1) - T(m), where m counts from the nearer end of the move.
.equ ACC 1500000                        ; steps/s2
.equ TOP 12500                          ; steps/s
.equ UNIT 16                            ; clocks. T counts these and must stay below 32768
.equ RAMP TOP * TOP // (2 * ACC)        ; steps to reach TOP
.equ K 2 * 60000000 * 60000000 // (ACC * UNIT * UNIT)   ; T(1) squared
.pin step uo2
.pin dir uo3
.thread 0
        pin step=0, dir=0
        cfg period, 0xFFFF              ; every edge loads the timer for the next one
        mov r5, 0                       ; r6:r5 is K m
        mov r6, 0
        mov r7, 0                       ; m
        st [r7], r7
table:  add r7, 1
        add r5, K & 0xFFFF
        adc r6, K >> 16
        mov r0, r5
        mov r1, r6
        mov r2, 0                       ; root, one more bit per turn
        mov r3, 0                       ; remainder
        lc 16
root:   add r0, r0                      ; the next two bits come down
        rcl r1
        rcl r3
        add r0, r0
        rcl r1
        rcl r3
        mov r4, r2
        shl r4, 2
        or r4, 1
        shl r2, 1
        jc one                          ; the remainder has 17 bits
        cmp r3, r4
        jnc zero
one:    sub r3, r4
        or r2, 1
zero:   djnz root
        st [r7], r2
        cmp r7, RAMP
        jnz table
        cfg phase, 1
        trst
move:   pop r6                          ; steps to go
        mov r1, 1
        tst r6, 0x8000
        jz ahead
        mov r1, 0
        xor r6, 0xFFFF
        add r6, 1
ahead:  mov r5, 0                       ; steps done
        jal r7, half
        cfg phase, r3
        pin.t dir=out(r1), phase        ; at rest, T(1) after the last step and T(1) before the next
        jmp low
loop:   add r5, 1
        sub r6, 1
        jal r7, half
        cfg phase, r3
        pin.t step=1, phase
low:    pin.t step=0, phase             ; halfway to the next
        cmp r6, 0
        jnz loop
        push host, r5
        jmp move
half:   mov r2, r5                      ; r3 = half the time to the next step, in clocks
        cmp r2, r6
        jlt near
        mov r2, r6
near:   mov r3, 60000000 // TOP // 2
        cmp r2, RAMP
        jge back
        ld r3, [r2 + 1]
        ld r4, [r2]
        sub r3, r4
        shl r3, 3                       ; UNIT / 2
back:   jr r7
