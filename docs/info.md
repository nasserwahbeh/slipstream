## How it works

Slipstream runs up to four small programs at once. Each program drives and reads pins with timing exact to one clock, so protocols such as UART, SPI and I2C are firmware rather than fixed hardware. Two lanes handle fast bit streams. A lane can sit between two devices, change chosen bits of a message while it passes, and correct its checksum (CRC) on the way.

The chip watches its own programs. A frame that passes through a lane leaves whole, with nothing changed but the bits the program named, their parity bits and the checksum, and it is valid, by the CRC the program set, exactly if it came in valid. If a program breaks that, `uo[1]` goes high and stays high until the host clears the alarm.

## How to test

1. Select the design, set the clock to 60 MHz and reset it.
2. Over SPI (mode 0, up to 6 MHz), read register 3. Send the bytes `20 03 00`, then read 16 bits. The answer is `0x5353`.
3. Load a program. Write its words to space 0, the start addresses to registers 4-7 and the allowed pins to registers 8-11. Then write the run bits to register 0.

`sw/board/bringup.py` does all of this on the demo board, tests both memories and runs a loopback that needs no wiring. So far it has run only against the simulated chip.

For a first program use `firmware/uart.s`: bytes written to queue 0 come out on `uo[2]` at 115200 baud.

Programs are lost when the design is deselected, because it is powered down. Load them again after selecting it.

`docs/SPEC.md` in the repository has the full SPI format and instruction set.

## External hardware

- **UART, SPI, JTAG, WS2812:** none.
- **I2C, 1-Wire, SWD, PS/2:** pull-up resistors on the `uio` pins used.
- **Low-speed USB (the chip is the host):** 15 kOhm pull-downs on D+ and D-, 27 Ohm in series with each.
- **10BASE-T:** transformer, line driver and a comparator on the receive pair.
- **CAN and LIN:** a transceiver.
