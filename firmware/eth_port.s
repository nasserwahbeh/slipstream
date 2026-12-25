; 10 Mbit/s Ethernet port. Thread 0 sends frames from data memory, thread 1 receives into it.
; Send: host writes the frame (no FCS) at 0, two bytes per word, low byte first, then queues its length to thread 0.
; Receive: frames land at 512; the host gets the length in bytes, with bit 15 set if the FCS was bad.
.thread 0
        cfg l0.cmd, 10          ; drop whatever the lane was doing, clear its flags
        cfg l0.mode, 0
        cfg l0.pins, 8 | 8<<4 | 9<<8 | 1<<12
        cfg l0.per, 6
        cfg l0.sof, 0xFFAB
        cfg l0.polyl, 0x1DB7
        cfg l0.polyh, 0x04C1
        cfg l0.width, 32
        cfg l0.mode, 1 | 0x10 | 0x40 | 0xC000   ; from queue, checksum from ones, inverted
send:   pop r4
        mov r0, 0x55
        lc 7
pre:    lput 0, r0
        djnz pre
        mov r0, 0xD5
        lput 0, r0
        mov r1, 0
body:   ld r0, [r1]
        add r1, 1
        lput 0, r0
        sub r4, 1
        jz done
        swap r0
        lput 0, r0
        sub r4, 1
        jnz body
done:   cfg l0.cmd, 1           ; append the FCS
busy:   jact0 busy
        lc 144                  ; 9.6 us between frames
gap:    djnz gap
        jmp send
.thread 1
        cfg l1.cmd, 10          ; drop whatever the lane was doing, clear its flags
        cfg l1.mode, 0
        cfg l1.pins, 8
        cfg l1.per, 6
        cfg l1.sof, 0xFFAB
        cfg l1.polyl, 0x1DB7
        cfg l1.polyh, 0x04C1
        cfg l1.width, 32
        cfg l1.mode, 1 | 0x20
rx:     mov r5, 0
        mov r1, 512
rb:     lget r0, 1
        tst r0, 0x8000
        jnz end
        add r5, 1
        mov r2, r0
        lget r0, 1
        tst r0, 0x8000
        jnz odd
        add r5, 1
        swap r0
        or r2, r0
        st [r1], r2
        add r1, 1
        jmp rb
odd:    st [r1], r2
end:    get r2, l1.rl           ; receiver residue of a good frame
        get r3, l1.rh
        cmp r2, 0xDD7B
        jnz bad
        cmp r3, 0xC704
        jz ok
bad:    or r5, 0x8000
ok:     push host, r5
act:    jact1 act
        jmp rx
