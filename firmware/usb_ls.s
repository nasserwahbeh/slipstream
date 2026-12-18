; Low-speed USB (1.5 Mbit/s) packets, host side. Firmware does SYNC, NRZI, bit stuffing, end of packet and CRC16 check.
; Send: packet bits after SYNC (PID, fields, CRC) in data memory from 0, first bit in bit 15. Queue {expect reply, bits}.
; Reply: raw levels are stored from 256, then decoded: destuffed bits from 512, first bit in bit 15 of each word.
; Host gets the number of bits, then the CRC16 remainder over everything after the PID (0x800D for a good data packet).
; 0xFFFF means no reply. Limit: the reply is decoded after it ends, too late to acknowledge it within the USB turnaround.
.pin dp uio0
.pin dm uio1
.thread 0
        cfg period, 40
idle:   pop r5
        cfg evt, 12
        cfg phase, 12
        mov r0, r5
        and r0, 0x7FFF
        mov r1, 0
        mov r4, 1               ; the last SYNC bit counts as a one
        pin dp=0, dm=1          ; J
        trst
        nop.t
        lc 7
sync:   pin.t dp=~, dm=~, loop sync
        nop.t
word:   ld r2, [r1]
        add r1, 1
        mov r3, 16
bit:    rcl r2                  ; next bit into C
        jc one
        pin.t dp=~, dm=~        ; 0: change level
        mov r4, 0
        jmp sent
one:    nop.t                   ; 1: hold
        add r4, 1
        cmp r4, 6
        jnz sent
        pin.t dp=~, dm=~        ; stuffed 0
        mov r4, 0
sent:   sub r0, 1
        jz eop
        sub r3, 1
        jnz bit
        jmp word
eop:    pin.t dp=0, dm=0
        nop.t
        pin.t dp=0, dm=1
        pin.t dp=z, dm=z
        tst r5, 0x8000
        jz idle
; receive raw levels, re-timed on every edge
        mov r1, 256
        mov r2, 0
        mov r4, 16
        mov r0, 0
        cfg phase, 20
        cfg evt, 1 | 0x60
        wait dp, 1, 180
        jnz first
        mov r0, 0xFFFF
        push host, r0
        jmp idle
first:  clr                     ; drop a tick left over from before the edge
raw:    pin.t dp=in(r2), msb
        get r3, pins
        tst r3, 3
        jz end                  ; SE0
        add r0, 1
        sub r4, 1
        jnz first
        st [r1], r2
        add r1, 1
        mov r4, 16
        jmp raw
end:    sub r4, 1               ; the SE0 sample was shifted in too
        shl r2, r4
        st [r1], r2
; decode r0 raw levels: r6 last level, r7 ones in a row, r5 CRC, r4 output word, r3 output count
        mov r1, 256
        mov r3, 0
        mov r5, 0xFFFF
        mov r6, 0
        mov r7, 0
dw:     ld r2, [r1]
        add r1, 1
        lc 16
db:     push t0, r2             ; spare register through our own queue
        shr r2, 15
        xor r6, r2              ; 1 where the level changed, so the bit is 0
        xor r6, 1
        cmp r7, 6
        jz stuffed
        shl r4, 1
        or r4, r6
        add r3, 1
        cmp r3, 17              ; SYNC is 8 bits, the PID 8 more
        jlt nocrc
        rcr r6
        crc r5, 0x8005
        rcl r6
        and r6, 1
nocrc:  add r7, 1
        tst r6, 1
        jnz store
stuffed: mov r7, 0
store:  mov r6, r2              ; remember the level
        tst r3, 15
        jnz next
        push t0, r1
        mov r1, r3
        shr r1, 4
        st [r1+511], r4
        pop r2
        pop r1
        jmp cont
next:   pop r2
cont:   shl r2, 1
        sub r0, 1
        jz fin
        djnz db
        jmp dw
fin:    mov r1, r3
        shr r1, 4
        mov r2, 16
        and r3, 15
        sub r2, r3
        shl r4, r2
        st [r1+512], r4
        shl r1, 4
        add r3, r1
        push host, r3
        push host, r5
        jmp idle
