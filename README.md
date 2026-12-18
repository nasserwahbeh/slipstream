# Slipstream

**A programmable protocol chip that can change a message while it is still passing through, and keep its checksum honest.**

- **Live rewriting at 10 Mbit/s Ethernet speed**, adding 0.2 us. Collecting and resending the shortest frame takes 57.6 us.
- **Proved for every program you can load:** a good frame stays good and a damaged frame stays damaged. A firmware bug can lose a frame, but it cannot forge one.
- **Speaks 12 protocols from firmware**, plus 8 more picked by a draw after the hardware was frozen. None of the 8 needed a hardware change.

Entry for the [Jane Street protocol emulator ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/). Tiny Tapeout, IHP 130 nm CMOS5L, 8x4 tiles. The final layout meets 60 MHz at every corner and passes all 10 checks of the official precheck.

![A frame rewritten in flight](docs/img/rewrite.svg)

> **Not yet done:** nothing has run on silicon or an FPGA board. All results come from simulation, proof and layout analysis.

**Start with the [write-up](docs/WRITEUP.md).** It takes about five minutes.

## See it work

You need Python 3.11, Icarus Verilog, and `pip install -r test/requirements.txt`. From `test/`:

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

Assemble with `python sw/ssasm.py prog.s -l -o prog.hex`. Examples are in [firmware/](firmware/) and [heldout/](heldout/).

The final layout, gate netlist and precheck results are in [gds/](gds/).

## Documents

| | |
|---|---|
| [Write-up](docs/WRITEUP.md) | The idea, the guarantee, the limits |
| [Specification](docs/SPEC.md) | Instructions, registers, exact timing |
| [Verification](docs/VERIFICATION.md) | Every claim, its check and the command to repeat it |
| [Physical design](docs/PHYSICAL.md) | Layout, timing, power |
| [Journal](docs/JOURNAL.md) | What went wrong and what changed |
| [AI use](docs/AI.md) | What AI did, and the steps taken against its mistakes |

Run every check with `scripts/check_all.sh` (Linux, with [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build)).

## Licence

Apache-2.0. The SRAM models and the files in `macro/` come from IHP's open PDK, also Apache-2.0.
