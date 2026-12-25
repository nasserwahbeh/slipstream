; FlexRay node, sending side, 10 Mbit/s: 6 clocks per bit. The queue holds the address of a frame in data memory: 5 indicator bits
; and frame ID; payload length in words << 9 | cycle; the payload. Both CRCs are made here, that of the frame while it is being sent.
; txen is low while txd carries a frame, as a FlexRay transceiver expects.
.pin txd uo2
.pin txen uo3
.equ A1 0x68                    ; the lane's checksum starts at 0; these three bytes take it to 0xFEDCBA, where channel A begins
.equ A2 0x24                    ; for channel B, 0xABCDEF: 0xE6, 0x8B, 0xFC
.equ A3 0xDD
.thread 0
        cfg l0.cmd, 10
        cfg l0.mode, 0
        cfg l0.per, 2           ; the lane drives no pin here, it only computes: 20 clocks per byte, the wire needs 60
        cfg l0.polyl, 0xCB00
        cfg l0.polyh, 0x5D6D
        cfg l0.mode, 0x13|8<<10
next:   pop r5
        ld r0, [r5]             ; indicators and frame ID
        ld r1, [r5+1]           ; length and cycle
        mov r3, 0x01A<<5        ; header CRC, 11 bits, over sync, startup, frame ID and length
        mov r2, r0
        shl r2, 3
        lc 13
        jal r6, hcrc
        mov r2, r1
        lc 7
        jal r6, hcrc
        mov r7, A1
        lput 0, r7
        mov r7, A2
        lput 0, r7
        mov r7, A3
        lput 0, r7
        mov r4, r1
        shr r4, 8               ; bytes of payload
        mov r2, r4
        add r2, 8
        push t1, r2             ; with header and CRC. Thread 1 begins now
        mov r2, r0
        jal r6, two
        mov r2, r1              ; length, upper 9 bits of the header CRC
        and r2, 0xFE00
        mov r7, r3
        shr r7, 7
        or r2, r7
        jal r6, two
        mov r2, r1              ; its lower 2 bits, cycle
        shl r2, 8
        shl r3, 9
        or r2, r3
        jal r6, one
        shr r4, 1
        jz tail
pay:    ld r2, [r5+2]
        jal r6, two
        add r5, 1
        sub r4, 1
        jnz pay
tail:   lc 12                   ; until the lane has finished the last two bytes
last:   djnz last
        get r2, l0.sh
        get r4, l0.sl
        jal r6, two
        mov r2, r4
        jal r6, one
        cfg l0.cmd, 8           ; back to 0 for the next frame
        jmp next
hcrc:   add r2, r2              ; the next bit into C
        crc r3, 0x385<<5
        djnz hcrc
        jr r6
two:    push t1, r2             ; both bytes of r2, the upper one first, to the wire and to the lane
        rev r7, r2
        lput 0, r7
        shl r2, 8
one:    push t1, r2             ; the upper byte only
        rev r7, r2
        lput 0, r7
        jr r6

.thread 1
        pin txd=1, txen=1
        cfg phase, 6
        cfg period, 6
frame:  pop r1                  ; bytes in this frame
        lc 9
        trst
tss:    pin.t txd=0, txen=0, loop tss   ; transmission start sequence: 9 bits
        pin.t txd=1             ; frame start sequence
byte:   pin.t txd=1             ; byte start sequence
        pin.t txd=0
        pop r0                  ; at 6 clocks per bit there is a free slot between two bits, but only in every other gap
        pin.t txd=out(r0), msb, sh
        pin.t txd=out(r0), msb, sh
        sub r1, 1
        pin.t txd=out(r0), msb, sh
        pin.t txd=out(r0), msb, sh
        pin.t txd=out(r0), msb, sh
        pin.t txd=out(r0), msb, sh
        pin.t txd=out(r0), msb, sh
        pin.t txd=out(r0), msb, sh
        jnz byte
        pin.t txd=0             ; frame end sequence
        pin.t txd=1
        pin.t txen=1
        lc 11                   ; channel idle delimiter
idle:   nop.t loop idle
        jmp frame
