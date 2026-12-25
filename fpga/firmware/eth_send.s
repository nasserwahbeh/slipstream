; The sender for the Ethernet demo. Thread 1 sends the frame that the PC put in data memory, through lane 1 to uo5.
; host/demo.py loads it together with firmware/eth_rewrite.s, which rewrites the frame on its way to uo2 and uo3.
; The PC pushes the length in bytes to queue 1. With bit 15 set the frame leaves as it is in memory, checksum included:
; that is how the PC sends a damaged one.
.thread 1
        cfg l1.pins, 11<<4
        cfg l1.per, 6
        cfg l1.sof, 0xFFAB
        cfg l1.polyl, 0x1DB7
        cfg l1.polyh, 0x04C1
        cfg l1.width, 32
        cfg l1.mode, 1 | 0x10 | 0x40 | 0xC000
send:   pop r5
        mov r4, r5
        and r4, 0x7FFF
        mov r0, 0x55
        lc 7
pre:    lput 1, r0
        djnz pre
        mov r0, 0xD5
        lput 1, r0
        mov r1, 0
body:   ld r0, [r1]
        add r1, 1
        lput 1, r0
        sub r4, 1
        jz done
        swap r0
        lput 1, r0
        sub r4, 1
        jnz body
done:   tst r5, 0x8000
        jnz raw
        cfg l1.cmd, 1           ; append the checksum
        jmp busy
raw:    cfg l1.cmd, 4           ; it is already in the data
busy:   jact1 busy
        lc 144                  ; 9.6 us between frames
gap:    djnz gap
        jmp send
