; SD card host on the SD bus, clock and command line: 400 kHz to identify a card, up to 2.5 MHz afterwards. Three queue words per command:
; kind of answer [15:14], command [13:8], half a clock period [7:0]; the argument, upper half first. The chip makes and checks the CRC7.
; Kinds: 0 none, 1 R1, R6 or R7, 2 R2, 3 R3. The host gets the answer as it came, in 3 words, or 9 for R2, whose first byte comes alone.
; Then comes 0 if its CRC7 is right; R3 has none. A single 0xFFFF means that no answer came within 64 clocks.
.equ CRC7 0x1200                ; x^7 + x^3 + 1, left-aligned
.pin clk uo2
.pin cmd uio0
.thread 0
        cfg phase, 75
        cfg period, 75          ; 400 kHz
        lc 80                   ; a card needs 74 clocks before its first command
        jmp idle
rest:   trst                    ; whole half periods again, however long the host took
        lc 8                    ; and 8 after each one
idle:   pin.t clk=1
        pin.t clk=0, loop idle
        pop r2
        pop r5
        pop r3
        mov r1, r2
        and r1, 0xFF
        mov r0, r2
        and r0, 0x3F00
        or r0, 0x4000           ; start bit 0, then 1 for the host
        mov r4, 0
        lc 8
        cfg phase, r1
        cfg period, r1
        jal r6, send
        mov r0, r5
        jal r6, word
        mov r0, r3
        jal r6, word
        mov r0, r4
        lc 7
        jal r6, send
        pin.t clk=0, cmd=1      ; end bit
        pin.t clk=1
        pin.t clk=0, cmd=z
        shr r2, 14
        jz rest
        mov r4, 0
        mov r3, 3               ; words in the answer
        mov r5, 15              ; bits in the first one, after the start bit
        cmp r2, 2
        jnz look
        mov r4, 0x7E00          ; the CRC in R2 leaves out the first byte: this cancels its 0111111
        mov r3, 9
        mov r5, 7
look:   trst
        lc 65
find:   pin.t clk=1, cmd=in(r1), msb    ; the level just before the edge
        pin.t clk=0
        jnc start
        djnz find
        push host, r1           ; nothing but ones
        jmp rest
start:  mov r1, 0
        lc r5
bit:    pin.t clk=1, cmd=in(r1), msb
        pin.t clk=0
        crc r4, CRC7
        djnz bit
        push host, r1
        trst                    ; the clock stands still while the host queue is full
        lc 16
        sub r3, 1
        jnz bit
        cmp r2, 3
        jz rest
        xor r4, CRC7            ; what the end bit leaves of a right CRC
        push host, r4
        jmp rest
word:   lc 16
send:   pin.t clk=0, cmd=out(r0), msb, sh
        crc r4, CRC7
        pin.t clk=1, loop send
        jr r6
