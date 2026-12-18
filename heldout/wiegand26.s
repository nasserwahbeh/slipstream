; Wiegand 26 reader. Pulses on D0 are zeros, on D1 ones. Host gets facility code, card number, and 1 if both parities hold.
.pin d0 ui3
.pin d1 ui4
.thread 0
n:      mov r1, 0               ; 26 bits in r2:r1
        mov r2, 0
        mov r5, 0               ; parity of the first 13 bits
        mov r6, 0               ; parity of the last 13
        mov r4, 0
b:      get r0, pins
        shr r0, 8
        and r0, 3
        cmp r0, 3
        jz b                    ; both idle high
        mov r3, 1
        tst r0, 2
        jz got                  ; D1 low
        mov r3, 0
got:    wait d0, 1
        wait d1, 1
        rcr r3
        rcl r1
        rcl r2
        mov r3, r1
        and r3, 1
        cmp r4, 13
        jge hi
        xor r5, r3
        jmp c
hi:     xor r6, r3
c:      add r4, 1
        cmp r4, 26
        jnz b
        mov r3, r2              ; facility: bits 24:17, card: bits 16:1
        shl r3, 15
        mov r0, r1
        shr r0, 1
        or r3, r0               ; card number
        shr r2, 1
        and r2, 0xFF
        push host, r2
        push host, r3
        xor r6, 1
        or r5, r6
        xor r5, 1
        push host, r5
        jmp n
