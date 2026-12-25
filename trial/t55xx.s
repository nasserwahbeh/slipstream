; Writes T55xx RFID tags as the reader does: 125 kHz on uo2 for a coil driver, with gaps. 24 field clocks between two gaps are a 0, 56 a 1.
; Queue: {password follows [5], page [4], lock [3], block [2:0]}, then the password if there is one, then the data, high words first.
; The program makes the field, the opcode and the gaps, and gives the first word back when the tag has had its time to program.
.pin coil uo2
.thread 0
        pin coil=0
        cfg phase, 100
        cfg period, 240         ; half a field clock
        mov r5, 375             ; a tag needs 3 ms of field before it listens
        jal r6, on
idle:   mov r5, 1               ; it lives on the field, so that never stops
        jal r6, on
        jq write
        jmp idle
write:  pop r0
        mov r5, 30
        jal r6, off             ; start gap
        mov r1, r0
        shl r1, 10
        or r1, 0x8000
        mov r2, 2
        jal r7, send            ; opcode: a 1, then the page
        tst r0, 32
        jz lock
        jal r7, word
        jal r7, word
lock:   mov r1, r0
        shl r1, 12
        mov r2, 1
        jal r7, send
        jal r7, word
        jal r7, word
        mov r1, r0
        shl r1, 13
        mov r2, 3
        jal r7, send            ; block
        mov r5, 750             ; programming takes up to 6 ms
        jal r6, on
        push host, r0
        jmp idle
word:   pop r1
        mov r2, 16
send:   add r1, r1              ; sends r2 bits of r1, bit 15 first
        mov r5, 24
        jnc zero
        mov r5, 56
zero:   jal r6, on
        mov r5, 20
        jal r6, off
        sub r2, 1
        jnz send
        jr r7
on:     pin.t coil=1            ; r5 field clocks with the field on
        pin.t coil=0
        sub r5, 1
        jnz on
        jr r6
off:    nop.t                   ; r5 field clocks without
        nop.t
        sub r5, 1
        jnz off
        jr r6
