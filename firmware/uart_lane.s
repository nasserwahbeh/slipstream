; The lane as a hardware UART: 115200 8E1 with a CRC-16 appended, for Modbus. Queue each byte; 0x100 ends the frame.
; Thread 1 receives on the other lane, sends every byte to the host and, at the end of a frame, 0x8000 and the remainder.
.equ PER 520                    ; clocks per bit: 520 + 213/256 is 115200 baud at 60 MHz
.equ FRAC 213
.equ GAP 12000                  ; a pause this long ends a frame
.thread 0
        cfg l0.cmd, 10          ; drop whatever the lane was doing, clear its flags
        cfg l0.mode, 0
        cfg l0.pins, 8<<4               ; uo2
        cfg l0.per, PER
        cfg l0.pfrac, FRAC
        cfg l0.sof, 0
        cfg l0.polyl, 0
        cfg l0.polyh, 0x8005
        cfg l0.width, 16
        cfg l0.mode, 1 | 2 | 0x10 | 0x40 | 0x200 | 8<<10 | 0x4000
n:      pop r0
        tst r0, 0x100
        jnz end
        lput 0, r0
        jmp n
end:    cfg l0.cmd, 1
w:      jact0 w
        jmp n
.thread 1
        cfg l1.cmd, 10          ; drop whatever the lane was doing, clear its flags
        cfg l1.mode, 0
        cfg l1.pins, 8                  ; ui3
        cfg l1.per, PER
        cfg l1.pfrac, FRAC
        cfg l1.gap, GAP
        cfg l1.polyl, 0
        cfg l1.polyh, 0x8005
        cfg l1.width, 16
        cfg l1.mode, 1 | 2 | 0x20 | 0x200 | 8<<10
r:      lget r0, 1
        push host, r0
        tst r0, 0x8000
        jz r
        get r1, l1.rh
        push host, r1
        jmp r
