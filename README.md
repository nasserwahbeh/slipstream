# Slipstream

**A programmable protocol chip that changes a message while it passes through, and corrects its checksum on the way.**

- **Live rewriting at 10 Mbit/s Ethernet speed.** A *lane*, the hardware path from one pin to another, changes bytes of a frame while it passes and adds 0.2 us. Collecting and resending even the shortest frame takes 57.6 us.
- **Proved for every program you can load:** a frame leaves a lane exactly as valid as the lane received it, by the CRC you set. If not, the chip raises an alarm that no program can clear. The final gates are proved to be the same circuit as the source.
- **11 protocols in firmware:** UART, SPI, I2C, 10BASE-T Ethernet, low-speed USB (packets), CAN (sending), JTAG, SWD, 1-Wire, WS2812 and Modbus.
- **20 more run without a hardware change.** They were picked by lot: eight from a list written for this project, before the hardware's [last corrections](heldout/CHANGES.md), and twelve after them, by a public random number, from the list of the [sigrok](https://sigrok.org/) project, whose own decoders then read the pins. Among those twelve are AC'97 at 12.288 MHz and FlexRay at 10 Mbit/s ([results](trial/README.md)).

**What it is good for:** changing traffic between two devices that you cannot change. [eth_rewrite.s](firmware/eth_rewrite.s) replaces a value in Ethernet messages to one port. [eth_limit.s](firmware/eth_limit.s) reads the price of an order as it passes and, if it is above a limit, inverts a byte behind it, so that the receiver finds the checksum wrong and drops the frame.

Entry for the [Jane Street protocol emulator ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/). Tiny Tapeout, IHP 130 nm CMOS5L, 8x4 tiles, 60 MHz.

[![A price changes while an Ethernet frame passes through the chip, and the checksum is corrected](film/loop.gif)](https://nasserwahbeh.github.io/slipstream/film.mp4)

*Recorded from the chip's Verilog. The [film](https://nasserwahbeh.github.io/slipstream/film.mp4) takes a minute and a half ([file](film/film.mp4)).*

> **Not yet done:** nothing has run on silicon or an FPGA board. All results come from simulation, proof and layout analysis.

**Start with the [write-up](docs/WRITEUP.md).** It takes about ten minutes.

## See it work

**In a browser:** open [web/index.html](web/index.html) from a copy of this repository. It is the chip's Verilog, compiled to WebAssembly. Change the price in an Ethernet frame while it passes, damage the frame, load a faulty program, or write your own.

**In the simulator:** you need Python 3.11, Icarus Verilog (not the one in OSS CAD Suite, which starts its own Python) and `pip install -r test/requirements.txt`. From `test/`:

```sh
make COCOTB_TEST_MODULES=test_eth COCOTB_TEST_FILTER=rewrite
```

Four Ethernet frames go in. The log shows which checksums were valid before and after, and the delay through the chip. Frame 2 is sent damaged and stays damaged:

```text
frame 0: 106 bytes, FCS in True out True
frame 1: 76 bytes, FCS in True out True
frame 2: 106 bytes, FCS in False out False
frame 3: 64 bytes, FCS in True out True
delay through the chip: 12 clocks = 200 ns = 2.00 bit times
```

Then load a faulty program, one instruction different. Its frame leaves with a valid checksum and four wrong bytes, so no receiver can tell from the checksum. The alarm tells:

```sh
make COCOTB_TEST_MODULES=test_robust COCOTB_TEST_FILTER=alarm_misplaced
```

## Write a program

A complete UART transmitter:

```asm
.pin tx uo2
.thread 0
        pin tx=1
        cfg phase, 8
        cfg period, 520             ; 60 MHz / 115200
send:   pop r0                      ; wait for a byte from the host
        trst                        ; start the bit clock
        pin.t tx=0                  ; start bit, exactly on a tick
        lc 8
bit:    pin.t tx=out(r0), sh, loop bit
        pin.t tx=1                  ; stop bit
        nop.t
        jmp send
```

Assemble with `python sw/ssasm.py prog.s -l -o prog.hex`. Examples are in [firmware/](firmware/), [heldout/](heldout/) and [trial/](trial/).

The final layout, gate netlist and precheck results are in [gds/](gds/).

## Documents

| | |
|---|---|
| [Write-up](docs/WRITEUP.md) | The idea, the promise, the limits |
| [Specification](docs/SPEC.md) | Instructions, registers, exact timing |
| [Verification](docs/VERIFICATION.md) | Every claim, its check and the command to repeat it |
| [Physical design](docs/PHYSICAL.md) | Layout, timing, power |
| [FPGA build](fpga/README.md) | The same chip on a Lattice board at 60 MHz, next to a judge that checks every bit. Ready to load, not yet tried on a board |
| [Journal](docs/JOURNAL.md) | What went wrong and what changed |
| [AI use](docs/AI.md) | What AI did, and the steps taken against its mistakes |

`scripts/check_all.sh` runs the proofs, the random tests and the tests at the pins in about seven minutes with 32 threads (Linux, with the setup above and, last in the PATH, the `bin` folder of [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build)).

## Licence

Apache-2.0. The SRAM models and the files in `macro/` come from IHP's open PDK, also Apache-2.0. Those in `macro/` are [edited](docs/PHYSICAL.md#the-sram-power-problem-and-why-the-fix-is-safe).
