# Slipstream on an FPGA board

The chip's own Verilog, with FPGA memory in place of its two SRAMs, on a [Lattice ECP5 Evaluation Board](https://www.latticesemi.com/products/developmentboardsandkits/ecp5evaluationboard) (LFE5UM5G-85F-EVN) at the chip's real 60 MHz. A PC talks to it over one USB serial adapter. Next to the chip sits a **judge** that shares no logic with it: it sends Ethernet frames back to back, damages a quarter of them and checks every bit that comes back.

> **Not yet tried on a board.** The bitstream meets 60 MHz after routing, and the complete design passes 13 tests in simulation, driven by the same Python that will talk to the real board.

| Check | Result |
|---|---|
| Speed after routing, worst case | 83.2 MHz; 60 is needed. 13,428 of 83,640 logic cells and 2 of 208 memory blocks |
| Simulation, `fpga/sim/run.sh` | 13 of 13, four of them with a fault that the judge must report |

## Build and load

With [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build) on Linux:

```sh
fpga/build.sh                                      # a few minutes, writes fpga/out/slipstream.bit
openFPGALoader -b ecp5_evn fpga/out/slipstream.bit
```

The board needs its 12 V supply. Fit jumper JP2, leave JP1 open. One light then blinks about once a second. The others show: judge busy, frames good, any error, clock locked, alarm or interrupt from the chip.

From Windows, hand the board to WSL first, with [usbipd-win](https://github.com/dorssel/usbipd-win): `usbipd list` shows its number, then `usbipd bind --busid 4-4` (once, as administrator) and `usbipd attach --wsl --busid 4-4`.

## Wire it

Use only 3.3 V signals. Pin numbers are those of the 40-pin header JP8.

| For | Connect |
|---|---|
| PC link | adapter TXD to 10, RXD to 8, GND to 6 |
| Modbus | second adapter TXD to 12 (`ui3`), RXD to 26 (`uo2`), GND to 9 |
| Any I2C chip | SDA to 3, SCL to 5, GND to 6, and its own 3.3 V supply: the header gives none |
| Judge through the pins | 29 to 12, and 26 to 23 |
| Network port | 31 through 47 ohm to cable pin 3, 33 through 47 ohm to cable pin 6, 470 ohm between the two. Never to a socket that supplies power over Ethernet |

## Run it

```sh
pip install pyserial
python fpga/host/demo.py --port /dev/ttyUSB0 selftest
python fpga/host/demo.py --port /dev/ttyUSB0 soak --hours 8 --csv soak.csv      # about 6,000 frames a second, no wires
python fpga/host/demo.py --port /dev/ttyUSB0 soak --bypass --seconds 10         # the judge without the chip: must FAIL
python fpga/host/demo.py --port /dev/ttyUSB0 modbus --a /dev/ttyUSB1 --b /dev/ttyUSB1
python fpga/host/demo.py --port /dev/ttyUSB0 i2c
python fpga/host/demo.py --port /dev/ttyUSB0 ethernet
python fpga/host/demo.py --port /dev/ttyUSB0 limit
```

**`soak`** passes if `forged`, `lost`, `wrong` and `missing` stay 0. One frame in four must come back untouched: it goes to another port, is TCP, is a fragment, or has a UDP checksum. The alarm does come on, and should: where the damage hit the length field of a frame, the program computes the wrong place for the correction, and the chip says so.

**`ethernet`** uses the PC's own network port as the judge. The chip sends frames that say `price = 0100` and rewrites them to `price = 0099` on the way out. Every fifth frame is damaged on purpose; the port must count it as an error and not deliver it. Watch with Wireshark, filter `udp.port == 5000`. If there is no link light, set the port to 10 Mbit/s half duplex, then swap the two wires.

**`limit`** uses the same port. The chip sends orders at prices from 90 to 109 through [eth_limit.s](../firmware/eth_limit.s), which stops those above 99. The port must deliver the others and count these as errors. The demo itself passes if the chip reports exactly the orders above the limit.

## Files

| | |
|---|---|
| `rtl/ss_fpga.v` | the chip, the PC link, the judge and the board's registers |
| `rtl/eth_judge.v` | the judge |
| `board/` | top level, pins and clock for the board |
| `host/demo.py` | every demo |
| `firmware/eth_send.s` | sends the frames for `ethernet` and `limit`; what happens to them on the way is `eth_rewrite.s` or `eth_limit.s`, as on the chip |
