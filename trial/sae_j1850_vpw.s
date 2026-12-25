; SAE J1850 VPW node for an external transceiver, 10.4 kbit/s. tx high drives the bus high, bus is what the transceiver reads.
; Queue: number of bytes, up to 11, then one byte per word. The chip adds the CRC-8, waits until the bus has been free for 300 us
; and sends. A zero beats a one: when another node sends a zero against a one, the chip lets go at once and tries again after
; that node's message. Host gets the number of attempts.
.equ US 60                              ; clocks
.equ SLOTS US // 4                      ; the same for wait
.equ SOF 200 * US
.equ LONG 128 * US                      ; 0 while the bus is high, 1 while it is low
.equ SHORT 64 * US                      ; the other way round
.equ TRIP 16                            ; us through the transceiver and back, 9 to 24
.equ POLY 0x1D00
.pin tx uo2
.pin bus uio1
.thread 0
        pin tx=0
        cfg period, 0xFFFF              ; every edge loads the timer with the length of the symbol it begins
next:   pop r7
        mov r1, 0
fill:   pop r0
        st [r1], r0
        add r1, 1
        cmp r1, r7
        jnz fill
        mov r6, 0                       ; attempts
free:   wait bus, 0
        wait bus, 1, 240 * SLOTS        ; the last message is over
        jnz free
        wait bus, 1, (60 - TRIP) * SLOTS        ; a node that begins a little earlier is joined
        cfg phase, SOF
        pin tx=1, phase
        add r6, 1
        mov r5, 0xFF00                  ; CRC, left aligned
        mov r1, 0
data:   ld r0, [r1]
        swap r0, r0
byte:   add r1, 1
        lc 4
pair:   rcl r0                          ; bus low
        crc r5, POLY
        mov r3, LONG
        jc low
        mov r3, SHORT
low:    cfg phase, r3
        pin.t tx=0, phase
        wait bus, 0, 40 * SLOTS
        jz free                         ; still high: another node sends a zero where this one sent a one
        wait bus, 1, 20 * SLOTS
        jnz free
        jnc short
        wait bus, 1, 64 * SLOTS         ; a one: whoever goes high now sends a zero
        jnz free
short:  rcl r0                          ; bus high
        crc r5, POLY
        mov r3, SHORT
        jc high
        mov r3, LONG
high:   cfg phase, r3
        pin.t tx=1, phase
        djnz pair
        cmp r1, r7
        jlt data
        jnz end
        mov r0, r5                      ; after the last byte the CRC, inverted
        xor r0, 0xFFFF
        jmp byte
end:    pin.t tx=0
        wait bus, 0, 40 * SLOTS
        jz free
        push host, r6
        jmp next
