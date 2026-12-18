; DHT22 reader. Queue anything to start. Host gets three words: humidity, temperature, checksum byte in the high half,
; or 0xFFFF if the sensor does not answer.
.pin dq uio0
.equ US 60
.thread 0
        cfg od, 1
        pin dq=1
        cfg phase, 45*US        ; from the rising edge to the sampling point
        cfg period, 45*US
idle:   pop r0
        pin dq=0
        mov r2, 25              ; 1.1 ms start pulse
        trst
s:      nop.t
        sub r2, 1
        jnz s
        pin dq=1
        wait dq, 1
        wait dq, 0, 3000        ; response: 80 us low, 80 us high
        jz gone
        wait dq, 1, 3000
        jz gone
        wait dq, 0, 3000
        jz gone
        lc 16
        jal r6, bits
        push host, r1
        lc 16
        jal r6, bits
        push host, r1
        lc 8
        jal r6, bits
        shl r1, 8
        push host, r1
        jmp idle
bits:   mov r1, 0
b:      wait dq, 1, 3000
        jz gone
        trst
        pin.t dq=in(r1), msb    ; still high after 45 us: a one
        wait dq, 0, 3000
        jz gone
        djnz b
        jr r6
gone:   mov r1, 0xFFFF
        push host, r1
        jmp idle
