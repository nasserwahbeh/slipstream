; Sony infrared remote control (SIRC): 12, 15 or 20 bits as bursts of a 40 kHz carrier that is on for a third of the time.
; Two queue words per key: address[15:8] command[6:0], then frames[15:13] bits[12:8] extended[7:0]. A held key repeats every 45 ms.
.equ T 500                      ; a tick is a third of a carrier period. 72 ticks are 600 us, the unit of all bursts and spaces
.pin ir uo2
.thread 0
        pin ir=0
        cfg phase, T
        cfg period, T
key:    pop r0
        pop r1
        mov r4, r0              ; r5:r4 are the bits in the order they leave, lowest first: 7 of command, then the address
        shr r4, 8
        shl r4, 7
        and r0, 0x7F
        or r4, r0
        mov r0, r1              ; and in the 20-bit code the extended bits
        shl r0, 12
        or r4, r0
        mov r5, r1
        and r5, 0xFF
        shr r5, 4
        mov r3, r1
        shr r3, 13
        shr r1, 8               ; a 1 above the last bit marks the end
        mov r7, 1
        shl r7, r1
        tst r1, 16
        jz low
        or r5, r7
        jmp go
low:    or r4, r7
go:     trst
frame:  mov r0, r4
        mov r1, r5
        mov r2, 75              ; units until the next frame starts
        mov r7, 4               ; the start burst
send:   jal r6, burst
        cmp r1, 0
        jnz bit
        cmp r0, 1
        jz rest                 ; only the mark is left
bit:    mov r7, r0
        and r7, 1
        add r7, 1               ; one unit for a 0, two for a 1. Leaves C at 0
        rcr r1
        rcr r0
        jmp send
rest:   nop.t
        jal r6, space
        jnz rest
        sub r3, 1
        jnz frame
        jmp key
burst:  nop.t                   ; the last tick of the space before: gives the instructions between two bursts two ticks
        sub r2, r7
unit:   lc 24                   ; r7 units of carrier, then a space
wave:   pin.t ir=1
        pin.t ir=0
        nop.t loop wave
        sub r7, 1
        jnz unit
space:  lc 71
quiet:  nop.t loop quiet
        sub r2, 1
        jr r6
