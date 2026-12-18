; I2C target: a 1 KB memory with an 8-bit pointer, like a small EEPROM. Writes: pointer, then data. Reads continue.
.equ ADDR 0x50
.pin sda uio0
.pin scl uio1
.thread 0
        cfg od, 3
        pin sda=1
idle:   cfg evt, sda | 0x10     ; e = SDA falling
find:   nop.e
        jlo scl, find           ; not a START unless SCL is high
got:    wait scl, 0
        jal r6, rx
        mov r2, r1
        shr r2, 1
        cmp r2, ADDR
        jnz idle
        jal r6, ack
        tst r1, 1
        jnz read
        jal r6, rx
        mov r5, r1
        jal r6, ack
wr:     jal r6, rx
        st [r5], r1
        add r5, 1
        and r5, 0xFF
        jal r6, ack
        jmp wr
read:   ld r1, [r5]
        add r5, 1
        and r5, 0xFF
        swap r1
        lc 8
tb:     pin sda=out(r1), msb, sh
        wait scl, 1
        wait scl, 0
        djnz tb
        pin sda=1
        wait scl, 1
        pin sda=in(r2), msb
        mov r3, r2
        tst r3, 1
        jnz idle                ; NACK ends the read
        wait scl, 0
        jmp read
; receive a byte into r1; leaves for a STOP or a repeated START
rx:     lc 8
        mov r1, 0
rb:     wait scl, 1
        pin sda=in(r1), msb
        mov r4, r1
        and r4, 1
hold:   get r7, pins            ; SDA and SCL sampled together
        tst r7, 2
        jz low
        and r7, 1
        cmp r7, r4
        jz hold
        jc idle                 ; SDA rose: STOP
        jmp got                 ; SDA fell: repeated START
low:    djnz rb
        jr r6
ack:    pin sda=0
        wait scl, 1
        wait scl, 0
        pin sda=1
        jr r6
