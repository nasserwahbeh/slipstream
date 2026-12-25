; Puts the chip back to its state after reset, apart from the memories. The driver runs it before each program,
; because stopping a thread does not stop its lane, release its pins or empty its queue.
.thread 0
        cfg l0.cmd, 10          ; give up a frame in progress and clear the sticky flags
        cfg l0.mode, 0
        cfg l1.cmd, 10
        cfg l1.mode, 0
        cfg l0.cmd, 10          ; once more, in case a frame began in between
        cfg l0.mode, 0
        cfg l1.cmd, 10
        cfg l1.mode, 0
        cfg od, 0
        pin uio0=z, uio1=z
        pin uio2=z, uio3=z
        pin uio4=z, uio5=z
        pin uio6=z, uio7=z
        pin uo2=0, uo3=0
        pin uo4=0, uo5=0
        pin uo6=0, uo7=0
.thread 1
regs:   mov r0, 0
        mov r1, 0
        mov r2, 0
        mov r3, 0
        mov r4, 0
        mov r5, 0
        mov r6, 0
        mov r7, 0
flush:  jq drop
        halt
drop:   pop r0
        jmp flush
