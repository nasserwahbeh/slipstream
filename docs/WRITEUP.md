# Slipstream

**Change a message while it is still passing through the chip, and keep its checksum honest. Proved for every program you can load.**

Slipstream is a programmable protocol chip for the Jane Street protocol emulator competition (Tiny Tapeout, IHP 130 nm CMOS5L, 8x4 tiles). It speaks UART, SPI, I2C and others from firmware. What sets it apart is what it can do *between* two devices: at 10 Mbit/s Ethernet speed it can rewrite chosen bytes of a frame and correct the checksum before the frame has finished arriving.

![A frame rewritten in flight](img/rewrite.svg)

## The idea in one minute

A checksum (CRC) covers the whole frame, so changing a byte should mean collecting the frame, editing it and computing a new checksum. That costs a full frame of delay: 57.6 us for the shortest Ethernet frame.

But a CRC is linear. If some bits are flipped, the change in the checksum depends only on **which bits were flipped**, not on the rest of the frame. So the chip keeps one small register, the *correction*, that follows only the flips. When the checksum field passes, the correction is applied to it. Nothing else is stored.

This has a consequence that matters more than the speed. The chip never computes a fresh checksum, so it can never put a valid one on damaged data:

> **A good frame stays good. A damaged frame stays damaged.**

A box that recomputes checksums breaks the second half. It turns a corrupted frame into a valid one, and nobody downstream can tell.

## What it costs

Measured in simulation at the pads, 60 MHz clock:

| Method | Delay added to a 64-byte frame |
|---|---|
| Collect, edit, resend | 57.6 us or more |
| Slipstream, length unknown (*tail* mode) | 4.0 us: it holds the last 38 bits |
| Slipstream, length read from a header | **0.2 us, two bit times** |

Two modes exist because Ethernet does not announce where the checksum starts. If firmware can read the length from a header, it tells the lane the position. If not, the lane holds the last 38 bits, and when the frame ends the checksum is still inside.

There is a third option that falls out of the mathematics: the correction can be applied to *any* 32 bits after the edit that nobody cares about, such as padding. The original checksum is then right without being touched.

## The guarantee

Let A be a receiver's checksum register run over what came in, B the same over what went out, and S the correction register. The proof shows that at every moment of every frame:

    A xor B = S

Everything follows from that. When S has been paid out it is zero, so A = B: the output is valid exactly when the input was. If firmware makes a mistake and never pays it out, S is not zero, so a good frame comes out *invalid* and is rejected. **A firmware bug can lose a frame, but it cannot forge one.**

The proof is on the real RTL, unbounded in time, with the polynomial, the edits, the data and the timing all left free. Two companion proofs show that edits cannot change *when* anything leaves, and that one thread cannot touch another's registers or pins.

## How the chip works

![Block diagram](img/blocks.svg)

- **Four threads share one pipeline in strict turns.** Each gets one instruction every four clocks whatever the others do, so timing can be read off the program.
- **Pin changes are armed, then fired.** An instruction says what should happen; a timer tick or an input edge decides exactly when. Firmware gets one-clock accuracy from a four-clock loop.
- **Two lanes do the per-bit work.** A lane recovers the bit clock, finds the start of a frame, shows bytes to firmware, applies edits and tracks the checksum. No lane setting is named after a protocol.

The same lane covers four jobs, because each is a stream between two ends:

| Job | From | To |
|---|---|---|
| Send | firmware | wire |
| Receive | wire | firmware |
| Watch | wire | firmware and wire |
| Rewrite | wire | wire |

## Flexibility: what it was not designed for

The main protocols were in mind while I designed the chip: UART, SPI (all four modes, controller and target), I2C (controller and target, 100 and 400 kHz), 10BASE-T Ethernet, low-speed USB, CAN, JTAG, SWD, 1-Wire, WS2812 and Modbus.

To test the rest fairly, I committed a list of 20 more protocols, froze the hardware, and let the hash of the frozen RTL pick eight: DHT22, HD44780, LIN, MIDI, NEC infrared, PS/2, RC5 and Wiegand. **All eight work without a hardware change.** `python heldout/draw.py` repeats the draw.

## Limits

- **Nothing here has run on silicon or on an FPGA board yet.** Every number comes from simulation, proof or layout analysis.
- Ethernet and CAN need external line circuits. The chip has digital pins only.
- Live rewriting works for checksums that are linear over XOR. The ones' complement sums in IP and UDP headers are not, so the Ethernet demo edits UDP payloads whose UDP checksum is off (allowed in IPv4).
- Live rewriting does not cover bit-stuffed protocols (USB, CAN), where an edit can change the length of the frame. I measured that: 29% of one-byte USB edits and 64% of CAN edits would. The chip *speaks* both from firmware.
- Low-speed USB replies are decoded after they end, too late to acknowledge them in time. Packets work; a complete USB host does not.
- CAN runs at 500 kbit/s and transmits only.

## Related work

[SPLICE](https://github.com/Prajesh-47/ASIC_Competition), another entry, had already used CRC linearity to rewrite live Modbus traffic in firmware, one character late, and it leaves damaged frames damaged too. The trick itself is not my invention. What is new here, as far as I know, is doing it in the bit path at Ethernet speed, the tail mode for frames of unknown length, and the proof over every program.

[Escapement](https://github.com/parthDOOM/escapement) sets the bar for proving timing in this competition. The SRAM power scheme is Tiny Tapeout's, adapted from [Ken Pettit's](https://github.com/kdp1965/ihp-um-janestreet-prism). [tickertape](https://github.com/215philadphia/tickertape-sram-smoke) documents the same SRAM obstruction problem.

## Read next

| | |
|---|---|
| [VERIFICATION.md](VERIFICATION.md) | Every check, its result and how to repeat it |
| [SPEC.md](SPEC.md) | Instructions, registers and exact timing |
| [PHYSICAL.md](PHYSICAL.md) | Layout, timing and power |
| [JOURNAL.md](JOURNAL.md) | What went wrong and what changed because of it |
| [AI.md](AI.md) | How AI was used |
