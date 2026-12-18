# Verification

Each claim has a check that has been run, and for the important ones a deliberate fault that the check must catch. `scripts/check_all.sh` runs all of it except the layout.

## 1. Proofs on the real RTL

`python formal/run.py` (SymbiYosys, induction, unbounded in time). Program, memory contents, pins, edits and configuration are all free.

| Claim | Property |
|---|---|
| The correction always equals the damage done | `honest`: receiver checksum over the input, xor the same over the output, equals S |
| With no edits, every bit leaves as it came | `clean` |
| A release pays the correction out in full | `paying`, `paid` (polynomial left-aligned, as the spec requires) |
| Symbols leave in the order and with the value they entered | `order`, `same` |
| Transmit bytes leave in order and unchanged | `border` |
| Edits cannot change when anything leaves | Two lanes with the same input and different edits stay in step: `same_state` |
| A thread's registers, flags and pc change only in its own slot | `own` |
| A pin moves only for a thread allowed to move it | `fence` |

Cover checks confirm that editing and a full release can really happen, so the proofs are not about an empty case. **15 planted bugs each stop the matching proof from going through.** They are listed in `formal/run.py`.

Limits: the proofs use a synchronous view of reset, and treat the falling-edge input samples as arbitrary values. `own` covers registers, flags, the loop counter and pc, not the shared data memory or queues, which threads share on purpose.

## 2. Model against RTL

`python test/cosim/cosim.py 600 4000` runs random programs on the RTL and on a Python model written from the spec. Every register, flag, pc, timer, queue level and pin must match on every clock. 600 of 600 programs matched over 2.4 million clocks, with every opcode used. The lanes are not in this model; sections 1 and 3 cover them.

## 3. Tests at the pins

These load firmware through the SPI port of the full chip. The decoders share no code with the chip.

| Test | Judged by |
|---|---|
| Ethernet rewrite, tail mode, send, receive | Own Manchester decoder, zlib, scapy. Also +-200 ppm and 12 ns of edge jitter |
| Modbus rewrite | Own UART decoder, parity, CRC check value `0x4B37` |
| UART | Majority-vote decoder, sender 2% slow |
| SPI controller, modes 0-3, and target | Slave model with setup-time check; target up to 3.75 MHz |
| I2C controller and target | Every I2C timing limit at 100 and 400 kHz, clock stretching, repeated START, NACK |
| USB low speed | Independent NRZI and stuffing, device 0.8% off frequency, CRC16 |
| CAN | Node that checks stuffing and CRC-15, acknowledges, stays silent, or wins arbitration |
| JTAG, SWD, 1-Wire, WS2812 | State machine models of each device |
| Host port | Memories, refusals, replacing one thread while another keeps exact time |
| Eight held-out protocols | Decoders written from each protocol's description |

NEC and RC5 are simulated with time compressed eight times.

## 4. Would the tests notice a fault?

`python test/mutate.py 100 11` plants random small faults in the RTL. First round: **91 of 100 caught**. The survivors showed which features had no test, and those tests now exist. A second round with fresh faults (seed 22) caught **89 of 100**. Of its 11 survivors, two sit in logic that a proof shows can never run, and others led to `test_more:gaps` and a proof of the transmit byte queue. The survivors are not hidden: rerun the command to see each one.

## 5. After layout

`scripts/gl_test.sh <netlist>` runs the same pin-level tests on the final gates with the PDK's cell models. Sixteen pass on layout t5: host port and live reload, the board driver, Ethernet (rewrite, stress, tail, send and receive), UART, SPI in all modes, I2C controller and target, Modbus rewrite, USB, CAN, the lane flags, and LIN from the held-out set.

These check logic, not delays. Delays are covered by static timing at all three corners. See [PHYSICAL.md](PHYSICAL.md) for LVS, DRC and precheck.

## What is not verified

- No hardware run, so no measured pad delays. The 0.2 us delay excludes the pads and Tiny Tapeout's multiplexer (about 10 ns, their estimate).
- No real Ethernet, USB or CAN equipment has been connected.
- Glitches on the pads during power-up were not studied.
