; Rewrite a UDP message on a live 10 Mbit/s Ethernet line. Thread 0 owns lane 0.
; Replaces the four bytes from offset WHERE on with V0..V3, in IPv4 frames to UDP port PORT. Everything else passes untouched:
; ARP, IPv6, TCP, VLAN tags, IP options, fragments, messages too short for the field, and messages with a UDP checksum.
; That sum stands before the data, so it has left by the time the data changes. IPv4 allows 0 in its place.
; The frame length comes from the IP header, so the checksum correction lands on the FCS
; and the added delay stays at two bit times.
; While the line is quiet it sends a link pulse every 16 ms, so the port at the other end keeps its link.
; For the other direction run a copy in another thread, on lane 1.
.equ WHERE 50           ; 44 or more
.equ PORT 5000
.equ V0 0xDE
.equ V1 0xAD
.equ V2 0xBE
.equ V3 0xEF
.equ RXP 8              ; ui3
.equ TXP 8              ; uo2, and uo3 carries the complement
.equ MODE 0x61          ; enable, tap, drive pins
.equ LAG 0
.equ QUIET 60000        ; turns of a 16-clock loop between link pulses: 16 ms, the standard allows 8 to 24
.pin txp uo2
.pin txn uo3
.thread 0
        pin txp=0, txn=0
        cfg phase, 6
        cfg period, 6
        cfg l0.cmd, 10          ; drop whatever the lane was doing, clear its flags
        cfg l0.mode, 0
        cfg l0.pins, RXP | TXP<<4 | (TXP+1)<<8 | 1<<12
        cfg l0.per, 6           ; 60 MHz / 10 Mbit/s
        cfg l0.sof, 0xFFAB      ; end of the start-of-frame delimiter, newest bit last
        cfg l0.polyl, 0x1DB7
        cfg l0.polyh, 0x04C1
        cfg l0.width, 32
        cfg l0.lag, LAG
        cfg l0.mode, MODE
frame:  mov r7, QUIET
quiet:  jrx0 first              ; the first byte of a frame is there
        nop
        sub r7, 1
        jnz quiet
        jact0 frame             ; a frame is just beginning: no pulse now
        cfg l0.mode, 0          ; a lane that is on keeps its pins to itself
        trst
        pin.t txp=1
        pin.t txp=0             ; 100 ns later
        nop.t
        cfg l0.mode, MODE       ; a frame that began meanwhile has lost a little of its preamble, no more
        jmp frame

first:  lc 12                   ; bytes 0 to 11, both addresses
addr:   jal r6, get
        djnz addr
        jal r6, get             ; 12 and 13: IPv4
        cmp r0, 0x08
        jnz rest
        jal r6, get
        cmp r0, 0x00
        jnz rest
        jal r6, get             ; 14: with a header of 20 bytes
        cmp r0, 0x45
        jnz rest
        jal r6, get
        jal r6, get             ; 16 and 17: length of the packet
        swap r4, r0
        jal r6, get
        or r4, r0
        jal r6, get
        jal r6, get
        jal r6, get             ; 20 and 21: not a fragment
        tst r0, 0x3F
        jnz rest
        jal r6, get
        cmp r0, 0
        jnz rest
        jal r6, get
        jal r6, get             ; 23: UDP
        cmp r0, 17
        jnz rest
        lc 12                   ; 24 to 35
ips:    jal r6, get
        djnz ips
        jal r6, get             ; 36 and 37: destination port
        swap r3, r0
        jal r6, get
        or r3, r0
        cmp r3, PORT
        jnz rest
        jal r6, get
        jal r6, get
        jal r6, get             ; 40 and 41: no UDP checksum
        mov r3, r0
        jal r6, get
        or r3, r0
        jnz rest
        cmp r4, WHERE+4-14      ; the message reaches to the end of the field
        jlt rest
        cmp r4, 46              ; short packets are padded to 46 bytes
        jge big
        mov r4, 46
big:    add r4, 14
        shl r4, 3
        cfg l0.fpos, r4
        cfg l0.epos, WHERE*8
        cfg l0.edat, 0xFF00 | V0
        cfg l0.epos, WHERE*8+8
        cfg l0.edat, 0xFF00 | V1
        cfg l0.epos, WHERE*8+16
        cfg l0.edat, 0xFF00 | V2
        cfg l0.epos, WHERE*8+24
        cfg l0.edat, 0xFF00 | V3
rest:   jal r6, get             ; nothing more to do in this frame
        jmp rest

get:    lget r0, 0              ; the next byte, or the end of the frame
        tst r0, 0x8000
        jnz eof
        jr r6
eof:    jact0 eof               ; wait until the last bit has left
        get r1, l0.stat
        joq say                 ; never wait for the host: the next frame may follow at once
        jmp skip
say:    push host, r1
skip:   cfg l0.cmd, 2
        jmp frame
