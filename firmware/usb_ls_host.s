; Low-speed USB host, bit level: sends a packet from memory and captures the reply. 1.5 Mbit/s is 40 clocks a bit.
; Queue to thread 0: {reply expected [15], number of bits after SYNC [14:0]}; packet bits (PID, data, CRC) are in data
; memory from 0, 16 per word, first bit in bit 0. The firmware does SYNC, NRZI, bit stuffing and end of packet.
; Reply: destuffed bits from 256 on, then their number is sent to the host (0xFFFF: nothing came within 18 bit times).
.pin dp uio0
.pin dm uio1
.equ P 40
.thread 0
        cfg phase, 12
        cfg period, P
        jmp idle
; r0 bits left, r1 address, r2 current word, r3 bits left in the word, r4 ones in a row, r5 flags
idle:   pin dp=z, dm=z
        pop r5
        mov r0, r5
        and r0, 0x7FFF
        mov r1, 0
        mov r4, 0
        pin dp=0, dm=1          ; J, the low-speed idle state
        trst
        lc 7
sync:   pin.t dp=~, dm=~, loop sync     ; KJKJKJK
        nop.t                           ; and one more K: the eighth SYNC bit is a 1, so no change
        mov r4, 1
word:   ld r2, [r1]
        add r1, 1
        mov r3, 16
bit:    shr r2, 0
        tst r2, 1
        jnz one
        pin.t dp=~, dm=~        ; 0: change level
        mov r4, 0
        jmp sent
one:    nop.t                   ; 1: keep it
        add r4, 1
        cmp r4, 6
        jnz sent
        pin.t dp=~, dm=~        ; a stuffed 0 after six ones
        mov r4, 0
sent:   shr r2, 1
        sub r0, 1
        jz eop
        sub r3, 1
        jnz bit
        jmp word
eop:    pin.t dp=0, dm=0        ; SE0 for two bit times, then J
        nop.t
        pin.t dp=0, dm=1
        pin.t dp=z, dm=z
        tst r5, 0x8000
        jz done
; ---- receive: phase locks to every edge of D-
        cfg phase, P//2
        cfg evt, 1 | 0x60       ; dm, both edges reload the phase
        mov r1, 256
        mov r0, 0
        mov r2, 0
        mov r4, 0
        wait dp, 1, 180         ; first K
        jnz go
        mov r0, 0xFFFF
        jmp fin
go:     mov r6, 0               ; last level of D+ (J = 0)
hunt:   pin.t dm=in(r7)         ; skip SYNC: wait for two equal bits
        get r3, pins
        and r3, 3
        jz fin
        and r3, 1
        cmp r3, r6
        mov r6, r3
        jnz hunt
        mov r4, 1
rbit:   pin.t dm=in(r7)
        get r3, pins
        and r3, 3
        jz fin                  ; SE0
        and r3, 1
        xor r3, r6              ; 0: no change, the bit is 1
        xor r6, r3
        cmp r4, 6
        jz drop
        xor r3, 1
        rcr r3                  ; bit into C
        rcr r2                  ; and into the word
        add r0, 1
        jc grow
        jmp rest
grow:   jmp rest
drop:   mov r4, 0
        jmp rbit
rest:   tst r2, 0x8000
        jz zero
        add r4, 1
        jmp full
zero:   mov r4, 0
full:   tst r0, 15
        jnz rbit
        st [r1], r2
        add r1, 1
        jmp rbit
fin:    st [r1], r2
        cfg evt, 12
        cfg phase, 12
        push host, r0
done:   jmp idle
