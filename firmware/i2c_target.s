; I2C target: a 1 KB memory with an 8-bit pointer, like a small EEPROM. Writes: pointer, then data. Reads continue.
; Everything is decided while SCL is high, so SDA moves soon after SCL falls: at least 0.3 us later, as the standard asks,
; and well within its limit of 0.9 us at 400 kHz.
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
        tst r1, 1
        jnz read
        jal r6, ack
        jal r6, rx
        mov r5, r1
        jal r6, ack
wr:     jal r6, rx
        st [r5], r1
        add r5, 1
        and r5, 0xFF
        jal r6, ack
        jmp wr

read:   wait scl, 0
        nop
        nop
        nop
        pin sda=0               ; acknowledge the address
        wait scl, 1
next:   ld r1, [r5]
        add r5, 1
        and r5, 0xFF
        swap r1
        lc 8
tb:     wait scl, 0
        nop
        nop
        nop
        pin sda=out(r1), msb, sh
        wait scl, 1
        djnz tb
        wait scl, 0
        nop
        nop
        nop
        pin sda=1               ; the controller answers
        wait scl, 1
        pin sda=in(r2), msb
        tst r2, 1
        jz next
        jmp idle                ; NACK ends the read

; Receive a byte into r1 and return while SCL is still high. Only the first bit can turn out to be a STOP or a repeated START.
rx:     mov r1, 0
        wait scl, 1
        pin sda=in(r1), msb
hold:   get r7, pins            ; SDA and SCL sampled together
        tst r7, 2
        jz rest
        and r7, 1
        cmp r7, r1
        jz hold
        jc idle                 ; SDA rose: STOP
        jmp got                 ; SDA fell: repeated START
rest:   lc 7
rb:     wait scl, 1
        pin sda=in(r1), msb
        djnz more
        jr r6
more:   wait scl, 0
        jmp rb

ack:    wait scl, 0
        nop
        nop
        nop
        pin sda=0
        wait scl, 1
        wait scl, 0
        nop
        nop
        nop
        pin sda=1
        jr r6
