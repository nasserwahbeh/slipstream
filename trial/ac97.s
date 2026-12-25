; AC'97 controller. The codec makes BIT_CLK, 12.288 MHz: 4.88 of our clocks per bit, 256 bits per frame, 48,000 frames a second.
; Data memory, four words per frame: {read, register[6:0], 0[5:0], has samples, has a register access}, register data, left, right.
; Queue of thread 3: number of frames << 10 | address of the first. The host gets register and value for each answer of the codec and
; must fetch them before it asks for a fifth. Without work, or while the codec is not ready, empty frames go out.
.pin sync uio0
.pin clk uio1
.pin sdo uio2
.pin sdi uio3
.pin rst uio4
.pin mark uio5                  ; from thread 2 to threads 0 and 1. Nothing is connected here
.equ HEARD 1022                 ; two words from the codec's last frame: {ready, slot 1 valid, slot 2 valid, 0, register[6:0]}, value

; A thread has a slot every 4 clocks: enough for every bit, but not for loading the next word too. So two threads take turns. A pulse on
; mark sets the ticks of both once per frame, thread 1 with its rising edge and thread 0 one bit later. From there on two bits are
; 9 + 196/256 clocks. The pins change 14 to 47 ns after BIT_CLK falls. The codec needs 10 ns of hold time, and BIT_CLK rises after 36 to 45.
.thread 0                       ; bits 0, 2, 4 ...
        pin mark=0
        wait mark, 0            ; it floated until now
        cfg evt, mark | 16
        cfg phase, 25
        cfg frac, 196
        cfg period, 9
even:   lc 6                    ; words: the tag and slots 1 to 4. The other slots stay 0
        nop.e phase
ew:     pop r0
        pin.t sdo=out(r0), msb, sh
        shl r0, 1               ; the other thread's bit
        pin.t sdo=out(r0), msb, sh
        shl r0, 1
        pin.t sdo=out(r0), msb, sh
        shl r0, 1
        pin.t sdo=out(r0), msb, sh
        shl r0, 1
        pin.t sdo=out(r0), msb, sh
        shl r0, 1
        pin.t sdo=out(r0), msb, sh
        shl r0, 1
        pin.t sdo=out(r0), msb, sh
        shl r0, 1
        pin.t sdo=out(r0), msb, sh
        djnz ew
        jmp even

.thread 1                       ; bits 1, 3, 5 ... and SYNC
        cfg evt, mark
        cfg phase, 25
        cfg frac, 196
        cfg period, 9
odd:    lc 6
        nop.e phase
        pin.t sync=1            ; one bit before the frame
ow:     pop r0
        pin.t sdo=out(r0), msb, sh
        shl r0, 1
        pin.t sdo=out(r0), msb, sh
        shl r0, 1
        pin.t sdo=out(r0), msb, sh
        shl r0, 1
        pin.t sdo=out(r0), msb, sh
        shl r0, 1
        pin.t sdo=out(r0), msb, sh
        shl r0, 1
        pin.t sdo=out(r0), msb, sh
        shl r0, 1
        pin.t sdo=out(r0), msb, sh
        shl r0, 1
        pin.t sdo=out(r0), sync=0, msb, sh      ; down with the last bit of the tag
        djnz ow
        jmp odd

; Counts BIT_CLK, one pin action for each of the 256 falling edges in a frame, and reads SDATA_IN. Every edge sets the tick to 4 clocks
; later, so that SDATA_IN is taken about when BIT_CLK falls again. Each instruction between two pin actions costs 4 clocks, which the
; next five bits make up.
.thread 2
        mov r7, 0
        cfg evt, clk | 0x30
        cfg phase, 4
        wait rst, 0
        wait rst, 1
        wait clk, 0
        wait clk, 1
        cfg period, 100         ; longer than a bit: only edges make ticks
frame:  nop.t
        nop.t
        nop.t
        nop.t
        nop.t
        nop.t
        pin.t sdi=in(r1), msb   ; codec ready
        pin.t sdi=in(r1), msb   ; slot 1 valid
        pin.t sdi=in(r1), msb   ; slot 2 valid
        nop.t
        lc 12
tag:    nop.t loop tag
        pin.t sdi=in(r1), msb   ; slot 1: a zero and the register
        pin.t sdi=in(r1), msb
        pin.t sdi=in(r1), msb
        pin.t sdi=in(r1), msb
        pin.t sdi=in(r1), msb
        pin.t sdi=in(r1), msb
        pin.t sdi=in(r1), msb
        pin.t sdi=in(r1), msb
        nop.t
        lc 27
value:  pin.t sdi=in(r2), msb, loop value       ; the last 16 of these are the value in slot 2
        nop.t
        st [r7+HEARD], r1
        nop.t
        nop.t
        nop.t
        nop.t
        nop.t
        st [r7+HEARD+1], r2
        nop.t
        nop.t
        nop.t
        nop.t
        nop.t
        lc 185
rest:   nop.t loop rest
        pin.t mark=1            ; 9 bits before the frame
        pin.t mark=0
        jmp frame

.thread 3                       ; resets the codec, then builds one frame ahead: the full queues of threads 0 and 1 hold it back
        pin rst=0, sync=0
        pin sdo=0
        mov r7, 0
        mov r5, 0
        st [r7+HEARD], r5       ; not ready
        lc 20
low:    djnz low                ; 1.3 us, the codec needs 1
        pin rst=1
next:   ld r0, [r7+HEARD]       ; this comes at the start of a frame, thread 2 stores after slot 2
        ld r1, [r7+HEARD+1]
        tst r0, 0x100
        jz quiet
        joq tell
        jmp quiet
tell:   mov r2, r0
        and r2, 0x7F
        push host, r2
        push host, r1
quiet:  tst r0, 0x400
        jz none
        cmp r5, 0               ; frames left of this request
        jnz build
        jq start
none:   mov r2, 0
        lc 6
zero:   push t0, r2
        push t1, r2
        djnz zero
        jmp next
start:  pop r5
        mov r6, r5
        and r6, 0x3FF
        shr r5, 10
build:  ld r0, [r6]
        ld r1, [r6+1]
        mov r2, 0x8000          ; tag: valid frame
        tst r0, 1
        jz pcm
        or r2, 0x6000           ; slots 1 and 2
        tst r0, 0x8000
        jz pcm
        xor r2, 0x2000          ; a read has no data
pcm:    tst r0, 2
        jz send
        or r2, 0x1800           ; slots 3 and 4
send:   jal r4, both
        mov r2, r0              ; 16 bits of slot 1
        and r2, 0xFF00
        jal r4, both
        mov r2, r1              ; 4 of slot 1, 12 of slot 2
        shr r2, 4
        jal r4, both
        ld r3, [r6+2]
        shl r1, 12              ; 8 of slot 2, 8 of slot 3
        mov r2, r3
        shr r2, 8
        or r2, r1
        jal r4, both
        ld r1, [r6+3]
        shl r3, 8               ; 12 of slot 3, 4 of slot 4
        mov r2, r1
        shr r2, 12
        or r2, r3
        jal r4, both
        mov r2, r1              ; 16 of slot 4
        shl r2, 4
        jal r4, both
        add r6, 4
        sub r5, 1
        jmp next
both:   push t0, r2
        shl r2, 1
        push t1, r2
        jr r4
