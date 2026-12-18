; Rewrite IPv4 frames on a live 10 Mbit/s Ethernet line. Thread 0 owns lane 0.
; Replaces NBYTES (1 to 4) bytes at byte offset WHERE with V0..V3, in frames to UDP port PORT only.
; The frame length comes from the IP header, so the checksum correction lands on the FCS
; and the added delay stays near one bit. UDP checksum must be 0 (allowed for IPv4).
.equ WHERE 50
.equ PORT 5000
.equ V0 0xDE
.equ V1 0xAD
.equ V2 0xBE
.equ V3 0xEF
.equ RXP 8              ; ui3
.equ TXP 8              ; uo2, and uo3 carries the complement
.equ MODE 0x61          ; enable, tap, drive pins
.equ LAG 0
.thread 0
        cfg l0.pins, RXP | TXP<<4 | (TXP+1)<<8 | 1<<12
        cfg l0.per, 6           ; 60 MHz / 10 Mbit/s
        cfg l0.sof, 0xFFAB      ; end of the start-of-frame delimiter, newest bit last
        cfg l0.polyl, 0x1DB7
        cfg l0.polyh, 0x04C1
        cfg l0.width, 32
        cfg l0.lag, LAG
        cfg l0.mode, MODE
frame:  mov r5, 0               ; bytes seen
next:   lget r0, 0
        tst r0, 0x8000
        jnz eof
        add r5, 1
        cmp r5, 13
        jz type
        cmp r5, 17
        jz len
        cmp r5, 37
        jz port
        jmp next
type:   mov r6, r0              ; 0x08 for IPv4
        jmp next
len:    swap r4, r0             ; total length, high byte
        lget r0, 0
        add r5, 1
        or r4, r0
        cmp r4, 46              ; short payloads are padded to 46 bytes
        jge big
        mov r4, 46
big:    add r4, 14
        shl r4, 3
        cfg l0.fpos, r4
        jmp next
port:   swap r3, r0
        lget r0, 0
        add r5, 1
        or r3, r0
        cmp r3, PORT
        jnz next
        cmp r6, 8
        jnz next
        cfg l0.epos, WHERE*8
        cfg l0.edat, 0xFF00 | V0
        cfg l0.epos, WHERE*8+8
        cfg l0.edat, 0xFF00 | V1
        cfg l0.epos, WHERE*8+16
        cfg l0.edat, 0xFF00 | V2
        cfg l0.epos, WHERE*8+24
        cfg l0.edat, 0xFF00 | V3
        jmp next
eof:    jact0 eof               ; wait until the last bit has left
        get r1, l0.stat
        push host, r1
        cfg l0.cmd, 2
        jmp frame
