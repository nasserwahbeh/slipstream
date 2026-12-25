; Modified Miller code at 13.56 MHz / 128 = 105.9 kbit/s, as an NFC reader sends it to a type A card. Low is a pause of the field.
; Queue: 0x8000 + 7 bits for a short frame, or the number of bytes and then the bytes, one per word. The program makes the code
; and adds the start, the odd parity bits, CRC_A, the end and the silence before the next frame.
.pin tx uo2
.thread 0
        pin tx=1
        cfg phase, 100
        cfg frac, 152
        cfg period, 141         ; a quarter of a bit is 141.59 clocks
frame:  pop r0
        mov r1, r0
        tst r0, 0x8000
        jnz start
        pop r1                  ; have the first byte before the frame begins
start:  mov r4, 0xE             ; the quarters of the next 0, bit 0 first
        mov r5, 0xC6C6          ; CRC_A begins with 6363; crc shifts the other way, so both are mirrored
        trst
        add r4, 0               ; C = 0
        jal r6, bit
        tst r0, 0x8000
        jz long
        lc 7
short:  rcr r1
        jal r6, bit
        djnz short
        jmp end
more:   pop r1
long:   jal r7, byte
        sub r0, 1
        jnz more
        rev r1, r5
        jal r7, byte            ; the low byte of the CRC leaves the high one in its place
        jal r7, byte
end:    add r4, 0               ; the end is a 0, then nothing
        jal r6, bit
        lc 219                  ; 7000 / 13.56 MHz, the shortest time between two requests
guard:  nop.t
        djnz guard
        jmp frame
byte:   mov r2, 1               ; odd parity
        lc 8
next:   rcr r1
        crc r5, 0x1021
        jal r6, bit
        djnz next
        rcr r2
        jal r6, bit
        jr r7
bit:    jc one                  ; sends C: a 1 pauses in its middle, a 0 at its start, but a 0 after a 1 not at all
        mov r3, r4
        mov r4, 0xE
        jmp go
one:    mov r3, 0xB
        mov r4, 0xF
        xor r2, 1
go:     pin.t tx=out(r3), sh
        pin.t tx=out(r3), sh
        pin.t tx=out(r3), sh
        pin.t tx=out(r3), sh
        jr r6
