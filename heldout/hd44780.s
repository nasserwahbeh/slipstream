; HD44780 LCD, 4-bit bus. Queue {long wait [9], RS [8], byte}. The long wait is for clear and home.
.pin rs uo2
.pin e uo3
.pin d4 uio4
.pin d5 uio5
.pin d6 uio6
.pin d7 uio7
.equ US 60
.thread 0
        pin e=0, rs=0
        cfg phase, US//2
        cfg period, US//2       ; 0.5 us ticks
n:      pop r0
        mov r1, r0
        shr r1, 4
        mov r2, r0
        shr r2, 8
        pin rs=out(r2)
        jal r6, nib
        mov r1, r0
        jal r6, nib
        mov r3, 80              ; 40 us to execute
        tst r0, 0x200
        jz d
        mov r3, 3300
d:      trst
dl:     nop.t
        sub r3, 1
        jnz dl
        jmp n
nib:    pin d4=out(r1), sh
        pin d5=out(r1), sh
        pin d6=out(r1), sh
        pin d7=out(r1), sh
        trst
        pin.t e=1
        pin.t e=0
        nop.t
        jr r6
