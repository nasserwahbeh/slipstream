# A second draw, from somebody else's list

The [first draw](../heldout/CHANGES.md) used a list written by the author of the chip. This one takes that choice away:

| | First draw | This draw |
|---|---|---|
| Who wrote the list | The author of the chip | The sigrok project: its protocol decoders at commit `71f4514` |
| What was left out | What seemed impossible | Only what four rules in [pool.py](pool.py) remove: layers above another decoder, sigrok's own "Util" helpers, more than eight wires, and what the chip had already done. 44 remain in [pool.txt](pool.txt) |
| What picks | A hash of the chip | [drand](https://drand.love), a public random number that did not exist when this page was pushed |
| Who judges | Decoders by the same author | sigrok's own decoder, unmodified |

## Rules, fixed before the draw

1. drand's default network, round **6758816**, published on 25 December 2026 at **10:45:00 UTC**, picks twelve names: `python trial/draw.py`. GitHub's clock shows that this page was pushed earlier: see the start time of the workflow runs for the commit that added it.
2. The hardware does not change. `src/` stays as it is in that commit.
3. A protocol passes if one program, written after the draw, sends a message at the protocol's normal speed through the pins of the complete chip in simulation, and sigrok's decoder reads exactly that message from the recorded pins without a warning.
4. Where two sides talk, the chip plays the side that starts, and the test models the other one.
5. A message that lasts longer than 50 ms is simulated faster by a whole factor, which is stated, and the recording is stretched back before sigrok reads it.
6. Every result is reported here, also a failure, with the reason. Protocols that this chip cannot do count as failures.

## Result

**All twelve pass,** with no change to the hardware. `test/run.sh trial` repeats them in about four minutes; it needs sigrok, see [judge.py](judge.py). Each program is `NAME.s` in this folder, and its test is `test_NAME.py`.

| Protocol | The chip is | Speed | What sigrok read | Program |
|---|---|---|---|---|
| ac97 | the controller of a sound codec | 12.288 MHz. The codec makes the clock: 4.9 clocks of this chip per bit | Register writes, reads and stereo samples in 14 frames, to each of three codecs with clocks up to 0.03 % slow or fast | 174 words, 4 threads |
| flexray | a sending node in a car network, on channel A or B | 10 Mbit/s, the most in the standard | Five frames with 0 to 254 bytes. Both CRCs are made on the chip | 96 words, 2 threads, 1 lane |
| ir_sirc | a Sony remote control with its 40 kHz carrier | normal for a 12-bit code. Ten times faster for a held 15-bit key and a 20-bit code, together 127 ms. (The 20-bit code alone, 45 ms, did not need it) | Three keys, one of them held | 60 words, 1 thread |
| miller | the sending half of an NFC reader. No card answers | 106 kbit/s | A request, the example frame of the standard and a card selection. Parity and CRC are made on the chip | 55 words, 1 thread |
| pwm | a fan controller | 25 kHz | Nine duty cycles, changed while running. No period is cut or stretched | 23 words, 1 thread |
| rc_encode | a PT2262, the encoder in radio key fobs | 0.4 ms pulses, 16 times faster, because a message takes 205 ms | Two messages with low, high and open pins | 36 words, 1 thread |
| sae_j1850_vpw | a node on the data bus of older American cars | 10.4 kbit/s | Two messages with the chip's CRC-8. Each first loses against another node and gets through at the second attempt | 56 words, 1 thread |
| sdcard_sd | the host of an SD card, command line only | 400 kHz to identify the card, then 2.5 MHz | Two cards, 42 commands and answers. The chip makes and checks the CRC7 | 70 words, 1 thread |
| stepper_motor | a motor controller | up to 12,500 steps/s | 150 steps. The host sends only their number; the chip works out the time of each, for an even rise and fall of the speed | 69 words, 1 thread |
| t55xx | a writer for RFID tags | 125 kHz | A configuration, and a locked block behind a password | 57 words, 1 thread |
| tlc5620 | the controller of a DAC | 1 MHz, the most in the data sheet | Nine commands, three of which move all four outputs at once | 18 words, 1 thread |
| xy2-100 | the controller of a laser scan head | 2 MHz | 384 positions on each axis, 100,000 a second without a gap | 49 words, 2 threads |

## What this does not show

- **sigrok is generous about time.** It read a message whose bits were 1 % too long as if nothing were wrong. So each test also measures the pins against the standard or data sheet that it names. It also prints some checksums without checking them (SD, J1850, NFC); there the test or its model of the other side does.
- **SIRC and J1850:** sigrok does not read the chip's own pin there, but the output of a modelled infrared receiver, which removes the carrier, and the modelled bus wire.
- **NFC falls short of rule 4.** No card is modelled and the program cannot receive. The pin gives the pauses of the field, not the 13.56 MHz field itself.
- **Pad delays are left out.** AC'97 has the least room: data must leave 15 ns after the codec's clock edge, and here takes up to 10.8 ns. Pads and Tiny Tapeout's multiplexer add about 10 ns (their estimate), so on silicon it would miss that limit by up to 6 ns. The data would still be there 24 ns before the codec reads it.
- **Not whole standards.** AC'97 plays sound and does not record it. FlexRay only sends, and does not follow the clock of other nodes. SD leaves out the data lines, and its clock runs at 2.5 of the 25 MHz allowed. sigrok calls the card's five answers to command 55 "Non-existant (55)", and the test expects that. J1850 leaves out answers inside a message.
- **Rule 3 of the pool leaves out wide parallel buses.**
- **Who wrote it:** these programs, the tests and the models of the other side come from this project and were made after the draw, with AI tools ([AI.md](../docs/AI.md)). Independent are the list, the pick and the decoders.
