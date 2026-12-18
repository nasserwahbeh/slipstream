; CAN 2.0 transmitter, 500 kbit/s, for an external transceiver. Frame bits from SOF to the last data bit are in data
; memory from 0, first bit in bit 15; queue their number. Firmware adds CRC-15, bit stuffing and the delimiters, and
; compares the bus with what it sends in the middle of every bit. Result: 0 acknowledged, 1 no ACK, 2 lost arbitration.
; Each bit is four ticks. The work for a bit is done while its edge is already armed.
.equ Q 30
.pin tx uo2
.pin rx ui3
.thread 0
        pin tx=1
        cfg phase, 8
        cfg period, Q
idle:   pop r0                  ; bits left
        mov r1, 0               ; address
        mov r5, 0               ; CRC, left aligned
        mov r6, 0               ; zeros in a row
        mov r3, 0               ; ones in a row
        mov r4, 0               ; 1 once the CRC is being sent
        trst
word:   ld r2, [r1]
        add r1, 1
        lc 16
bit:    pin.t tx=out(r2), msb, sh       ; also leaves the bit in C
        crc r5, 0x8B32                  ; 0x4599 << 1
        jc one
        add r6, 1
        mov r3, 0
        nop.t
        nop.t
        jhi rx, lost
        nop.t
        cmp r6, 5
        jnz next
        pin.t tx=1                      ; five zeros: insert a one
        mov r3, 1
        mov r6, 0
        nop.t
        nop.t
        jlo rx, lost
        nop.t
        jmp next
one:    add r3, 1
        mov r6, 0
        nop.t
        nop.t
        jlo rx, lost                    ; someone else sends a dominant bit
        nop.t
        cmp r3, 5
        jnz next
        pin.t tx=0
        mov r6, 1
        mov r3, 0
        nop.t
        nop.t
        jhi rx, lost
        nop.t
next:   sub r0, 1
        jz part
        djnz bit
        jmp word
part:   tst r4, 1
        jnz tail
        mov r2, r5                      ; data done: send the CRC the same way
        mov r0, 15
        mov r4, 1
        lc 16
        jmp bit
tail:   pin.t tx=1                      ; CRC delimiter
        nop.t
        nop.t
        nop.t
        nop.t                           ; ACK slot
        nop.t
        nop.t
        pin.t rx=in(r2), msb
        and r2, 1
        lc 44                           ; ACK delimiter, end of frame, intermission
t:      nop.t
        djnz t
        push host, r2
        jmp idle
lost:   pin tx=1
        mov r2, 2
        push host, r2
        jmp idle
