# Slipstream

**Change a message while it is still passing through the chip, and correct its checksum on the way.**

Slipstream is a programmable protocol chip for the Jane Street protocol emulator competition (Tiny Tapeout, IHP 130 nm CMOS5L, 8x4 tiles). It speaks UART, SPI, I2C and others from firmware. What sets it apart is what it can do *between* two devices: at 10 Mbit/s Ethernet speed it rewrites chosen bytes of a frame while the frame passes, two bit times behind the input, and corrects the checksum at its end. AI tools were used throughout, for the architecture, RTL, firmware, proofs, tests and documents; [AI.md](AI.md) says how their work was checked.

![A frame rewritten in flight](img/rewrite.svg)

## The idea in one minute

A checksum (CRC) covers the whole frame, so whoever changes a byte must also fix the checksum. There are two usual ways:

- **Collect the frame, edit it, send it again.** That costs a full frame of delay: 57.6 us for the shortest Ethernet frame.
- **Compute a new checksum while forwarding.** Fast, but unless the box also checks the old one, a frame that arrived damaged leaves with a valid checksum, and nobody downstream can tell.

There is a third way. A CRC is linear: if some bits are flipped, the change in the checksum depends only on **which bits were flipped**, not on the rest of the frame. So the chip keeps one small register, the *correction*, that follows only the flips. When the checksum field passes, the correction is applied to it. Apart from the few bits in flight nothing else is stored, and damage that was already there stays visible.

That trick is old (see [Related work](#related-work)). The more interesting question is another one: when anybody can load any program into such a chip, what can still be promised about the frames that leave it?

## The promise

A frame that passes through a *lane*, the hardware path from one pin to another,

1. leaves whole,
2. has nothing changed but the bits the program named, the parity bits that go with them, and the checksum at its end,
3. is valid, by the CRC the program set, exactly if it came in valid.

**If a program breaks any of the three, the chip raises an alarm.** The alarm drives a pin and stays until the host clears it. No instruction can suppress or clear it.

This is proved on the real RTL, by induction, for every program, configuration, input signal and frame length, with two solvers, Bitwuzla and Boolector. Only the last register before the pin is tested instead.

### Why the alarm is there

The first version claimed: "A firmware bug can lose a frame, but it cannot forge one." It had a proof, and the proof was right, but it said less than the sentence. An attack on the claim showed two ways to break it:

- **Correct the checksum in the wrong place.** Change one instruction so that the correction is applied 14 bytes too early. The frame leaves with a *valid* checksum and four wrong bytes that nobody asked for.
- **Never correct it.** If a frame that already carries the new bytes is damaged in one of them, it arrives invalid and leaves valid. The same happens whenever the damage has the same checksum as the edit.

In both cases the checksum itself cannot give it away, because it is right. Only the lane knows how it got there. So the lane now watches three things: whether a correction is still owed when the frame ends, whether the frame goes on after the correction was paid, and whether anything that came in was dropped. That costs three flip-flops per lane and three in the host port, and it is what makes the promise true for every program.

### The mathematics

Let A be a receiver's checksum register run over what came in, B the same over what went out, and S the correction register. At every moment of every frame:

    A xor B = S

If S is zero when the frame ends, then A = B, so the output is valid exactly when the input was. A second set of properties shows *where* bits can change: only in positions that an accepted edit names, or while the correction is being paid. Without an alarm, that is at the very end. A separate proof shows that edits cannot change *when* anything leaves.

### What it does not promise

- It is about frames that pass through a lane. A program can also receive a frame and send its own copy with a fresh checksum. No alarm comes then.
- Valid means valid for the checksum the program set up. A program with the wrong polynomial keeps a promise about the wrong checksum.
- The chip cannot know whether the program named the right bits, or all of them in time. An edit that comes too late is dropped whole and reported in a flag, while the others of the same frame still happen.
- It is about bits, not about the signal. A program that sets the output to the wrong polarity, pin or bit rate sends a good frame that nobody can read, and no alarm comes.
- *Whole* means everything after the lane has found the bit clock. The first four bits of an Ethernet preamble are used up for that.
- The alarm does not hold a bad frame back. It has already left.

The [specification](SPEC.md#the-promise) has the complete list.

## What it is good for

Changing traffic between two devices that you cannot change. Two programs in this repository do that on Ethernet:

- **Replace a value.** [eth_rewrite.s](../firmware/eth_rewrite.s) writes four new bytes into the messages to one UDP port. All other traffic passes untouched.
- **Stop an order that has already begun to leave.** [eth_limit.s](../firmware/eth_limit.s) reads the price of an order while it passes. If the price is above a limit, the lane inverts one byte behind it and leaves the checksum as it is. The receiver finds the frame damaged and drops it. Orders below the limit are not held up for the check: they lose the same two bit times as all other traffic.

The second one breaks the promise on purpose, so every stopped order raises the alarm. The host can count them.

## What it costs

The first two rows are calculated. Slipstream's are measured in simulation at 60 MHz, without pad delays:

| Method | Delay added to a 64-byte frame | Earlier damage |
|---|---|---|
| Collect, edit, resend | 57.6 us or more | can be checked first |
| New checksum while forwarding | similar to Slipstream | hidden, unless the old checksum is checked too |
| Slipstream, length unknown (*tail* mode) | 4.0 us: it holds the last 38 bits | stays visible |
| Slipstream, length read from a header | **0.2 us, two bit times** | stays visible |

Two modes exist because Ethernet does not announce where the checksum starts. If firmware can read the length from a header, it tells the lane the position. If not, the lane holds the last 38 bits, and when the frame ends the checksum is still inside. In tail mode the lane finds the place itself, so the program needs no position. If it writes one anyway, or holds too few bits, the alarm tells.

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

These protocols were in mind while the chip was designed: UART, SPI (controller in all four modes, target in mode 0), I2C (controller and target, 100 and 400 kHz), 10BASE-T Ethernet, low-speed USB, CAN, JTAG, SWD, 1-Wire, WS2812 and Modbus.

For protocols it was not designed for, the hash of the frozen hardware source picked eight from a list of 20: DHT22 reader, HD44780 display, LIN commander, MIDI output, NEC and RC5 infrared transmitters, PS/2 device and Wiegand reader. **All eight run without a hardware change.**

That was a self-test, not independent evidence: the list, its order, the programs and the tests have the same author as the chip, and the list was committed after the freeze, together with the result. The hardware was corrected later for other reasons. [heldout/CHANGES.md](../heldout/CHANGES.md) lists every change, and all eight programs still pass unchanged.

So a second draw used a list from elsewhere. The [sigrok](https://sigrok.org/) project writes decoders for logic analysers. Four fixed rules took out those that read another decoder, helpers, buses with more than eight wires, and what the chip had already done. 44 were left. The rules, the list and the hardware were on GitHub before the public random number that picked twelve of them existed: AC'97, FlexRay, Sony infrared, Miller code (NFC), PWM, PT2262 key fobs, J1850, SD card, stepper motor, T55xx tags, the TLC5620 DAC and XY2-100 laser scanners. sigrok's own decoders then read the pins.

**All twelve pass without a hardware change,** in 18 to 174 words of program. Ten run at normal speed throughout, among them AC'97 at 12.288 MHz, which leaves 4.9 clocks per bit, and FlexRay at 10 Mbit/s. Messages longer than 50 ms, in the two others, were simulated 10 and 16 times faster. [trial/README.md](../trial/README.md) has the results and what they do not show.

You can try this yourself: [web/index.html](../web/index.html) runs the chip's Verilog in a browser, with an editor for programs.

## Limits

- **Nothing here has run on silicon or on an FPGA board yet.** Every number comes from simulation, proof or layout analysis. The [FPGA build](../fpga/README.md) is ready to load.
- The chip has digital pins only. Ethernet needs a line driver and a comparator, CAN and LIN a transceiver.
- The Ethernet rewriter sends link pulses while the line is quiet, so the port behind it keeps its link. It does not pass on the pulses it receives.
- Live rewriting works for checksums that are linear over XOR and whose bits are sent in the order of the division, as in Ethernet and Modbus. The ones' complement sums in IP and UDP headers are not linear, so the Ethernet demo edits UDP payloads whose UDP checksum is off (allowed in IPv4).
- Live rewriting does not cover bit-stuffed protocols (USB, CAN), where an edit can change the length of the frame. About 30% of one-byte USB edits and 65% of CAN edits would (`test/stuffing.py`). The chip *speaks* both from firmware.
- Low-speed USB replies are decoded after they end, too late to acknowledge them in time. Packets work; a complete USB host does not.
- Eight bidirectional pins, five inputs and six outputs: wide parallel buses do not fit.
- CAN runs at 500 kbit/s and transmits only. LIN uses the enhanced checksum, so not the diagnostic identifiers 0x3C and 0x3D.

## Related work

Correcting a checksum from the changed bits alone is an old idea. IBM filed a [patent](https://patents.google.com/patent/US5121396A/en) on it in 1988, and Annex G of IEEE 802.1D-1998 shows why it keeps earlier damage detectable. [Myrinet](http://electro.fisica.unlp.edu.ar/arq/downloads/Papers/Clusters/IEEE_Micro_1995_-_Myrinet.pdf) switches worked this way in the 1990s: a packet that arrived with a wrong CRC left with a wrong CRC. EtherCAT devices edit frames as they pass, and Microchip's [VSC8584](https://ww1.microchip.com/downloads/en/DeviceDoc/VMDS-10455.pdf) keeps a bad Ethernet frame bad after rewriting it. Holding the last bytes of a frame until its end is how Ethernet receivers have always found the checksum.

In this competition, [SPLICE](https://github.com/Prajesh-47/ASIC_Competition) did it first on live traffic, in firmware on Modbus, one character late. [ProEm](https://github.com/Vertrex-star/ProEm-Open-Source-Protocol-Emulator) proved CRC linearity in Lean. [Escapement](https://github.com/parthDOOM/escapement) sets the bar for proving timing.

A search for earlier work did not turn up a proof on the hardware source, with no time limit and for every program, of what an edited frame can look like when it leaves.

The SRAM power scheme is Tiny Tapeout's, adapted from [Ken Pettit's](https://github.com/kdp1965/ihp-um-janestreet-prism). [tickertape](https://github.com/215philadphia/tickertape-sram-smoke) documents the same SRAM obstruction problem.

## Read next

| | |
|---|---|
| [VERIFICATION.md](VERIFICATION.md) | Every check, its result and how to repeat it |
| [SPEC.md](SPEC.md) | Instructions, registers and exact timing |
| [PHYSICAL.md](PHYSICAL.md) | Layout, timing and power |
| [JOURNAL.md](JOURNAL.md) | What went wrong and what changed because of it |
| [AI.md](AI.md) | How AI was used |
