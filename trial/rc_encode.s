; Remote control encoder PT2262 (HX2262, SC5262) for a radio transmitter: twelve pins that are low, high or open, as pairs of pulses.
; Two queue words per message, bit n for pin An: its level, then a 1 if it is open. Sent as a frame of four code words, like the original.
.equ T 24000                    ; the short pulse, 400 us: four periods of a 10 kHz oscillator (3.3 megohms at 12 V)
.pin tx uo2
.thread 0
        pin tx=0
        cfg phase, T
        cfg period, T
key:    pop r4
        pop r1
        mov r0, r1
        xor r0, 0xFFFF
        and r0, r4              ; the first pulse of a pair is long only for a high pin
        or r1, r4               ; the second is long for an open pin too
        mov r5, 4
        trst
word:   mov r2, r0
        mov r3, r1
        lc 12
bit:    rcr r2
        jal r6, pulse
        rcr r3
        jal r6, pulse
        djnz bit
        pin.t tx=1              ; the sync bit: short, then 31 times as long low
        pin.t tx=0
        lc 30
gap:    nop.t loop gap
        sub r5, 1
        jnz word
        jmp key
pulse:  pin.t tx=1              ; high for one tick of four, or for three if C is set
        jc long
        pin.t tx=0
        nop.t
        nop.t
        jr r6
long:   nop.t
        nop.t
        pin.t tx=0
        jr r6
