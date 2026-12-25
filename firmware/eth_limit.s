; A limit check on a live 10 Mbit/s Ethernet line. An order whose price is above LIMIT does not arrive.
; When the price can be read, the start of the frame has already left, so the frame cannot be held back. Instead a byte behind the
; price is inverted and the checksum is not corrected: the receiver finds the frame damaged and drops it. One bit would do, but one bit
; is also what noise on the line damages most often, and the two could cancel out. If all eight ever do, only the alarm tells.
; Orders are IPv4 frames to UDP port PORT, and the price is the four digits from offset WHERE on. The check fails closed: a price that
; is missing or not a number, and UDP whose port it cannot read (fragments, IP options), are stopped too. All else passes untouched,
; also what is not IPv4. UDP checksums can stay on.
; A stopped frame raises the lane's alarm, because it came in valid and leaves invalid. The host also gets one word for each.
; While the line is quiet it sends a link pulse every 16 ms, so the port at the other end keeps its link.
.equ LIMIT 99
.equ WHERE 50           ; 42 to 56, so that every frame has a byte WHERE+7
.equ PORT 5000
.equ RXP 8              ; ui3
.equ TXP 8              ; uo2, and uo3 carries the complement
.equ MODE 0x61          ; enable, tap, drive pins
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
        cfg l0.lag, 0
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
        jal r6, get             ; 14: length of the header
        mov r5, r0
        jal r6, get
        jal r6, get             ; 16 and 17: length of the packet
        swap r4, r0
        jal r6, get
        or r4, r0
        jal r6, get
        jal r6, get
        jal r6, get             ; 20 and 21: fragment
        and r0, 0x3F
        mov r3, r0
        jal r6, get
        or r3, r0
        jal r6, get
        jal r6, get             ; 23: UDP
        cmp r0, 17
        jnz rest
        cmp r5, 0x45
        jnz stop
        cmp r3, 0
        jnz stop
        lc 12                   ; 24 to 35
ips:    jal r6, get
        djnz ips
        jal r6, get             ; 36 and 37: destination port
        swap r3, r0
        jal r6, get
        or r3, r0
        cmp r3, PORT
        jnz rest
        cmp r4, WHERE+4-14      ; the message reaches to the end of the price
        jlt stop
        lc WHERE-38
skip:   jal r6, get
        djnz skip
        mov r1, 0
        lc 4
digit:  jal r6, get
        sub r0, 0x30
        cmp r0, 10
        jge stop
        mov r2, r1              ; r1 = 10 * r1 + r0
        shl r2, 2
        add r1, r2
        shl r1, 1
        add r1, r0
        djnz digit
        cmp r1, LIMIT+1
        jlt rest
stop:   cfg l0.epos, 0x8000 | (WHERE+7)*8       ; the first bit of this byte is still to come: at the latest, it is in the checksum
        cfg l0.edat, 0xFFFF
rest:   jal r6, get             ; nothing more to do in this frame
        jmp rest

get:    lget r0, 0              ; the next byte, or the end of the frame
        tst r0, 0x8000
        jnz eof
        jr r6
eof:    jact0 eof               ; wait until the last bit has left
        get r1, l0.stat         ; 8: a frame was stopped. 2: the edit came too late
        cmp r1, 0
        jz clear
        joq say                 ; never wait for the host: the next frame may follow at once
        jmp clear
say:    push host, r1
clear:  cfg l0.cmd, 2
        jmp frame
