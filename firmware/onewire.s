; 1-Wire controller. Queue: 0x200 reset (reply 0 if a device is present), or a byte; reading is sending 0xFF.
.pin dq uio0
.thread 0
        cfg od, 1
        pin dq=1
        cfg phase, 60
        cfg period, 60          ; 1 us ticks
job:    pop r0
        tst r0, 0x200
        jnz reset
        lc 8
bit:    trst
        pin.t dq=0              ; every slot starts with a low pulse
        lc 8
        nop.t
        nop.t
        nop.t
        nop.t
        nop.t
        pin.t dq=out(r0), sh    ; 6 us: release for a 1
        mov r2, 6
w1:     nop.t
        sub r2, 1
        jnz w1
        pin.t dq=in(r1)         ; sample at 13 us
        mov r2, 52
w2:     nop.t
        sub r2, 1
        jnz w2
        pin.t dq=1              ; 66 us
        mov r2, 5
w3:     nop.t
        sub r2, 1
        jnz w3
        add r3, 1
        tst r3, 7
        jnz bit
        shr r1, 8
        push host, r1
        jmp job
reset:  trst
        pin.t dq=0
        mov r2, 480
r1a:    nop.t
        sub r2, 1
        jnz r1a
        pin.t dq=1
        mov r2, 69
r2a:    nop.t
        sub r2, 1
        jnz r2a
        pin.t dq=in(r1)
        mov r2, 410
r3a:    nop.t
        sub r2, 1
        jnz r3a
        shr r1, 15
        mov r3, 0
        push host, r1
        jmp job
