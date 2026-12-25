# Verification

Each claim has a check that has been run, and for the important ones a deliberate fault that the check must catch. `scripts/check_all.sh` runs sections 1 to 4. On GitHub the `checks` workflow does the same and repeats the proof of section 6, and the `gds` workflow runs seven of the tests on the final gates. Fault injection (section 5) is a separate command.

## 1. Proofs on the real RTL

`python formal/run.py` (SymbiYosys, induction, unbounded in time). Program, memory contents, pins, edits and configuration are all free. Four proofs and a cover check, each run with two solvers, Bitwuzla and Boolector, in half a minute altogether.

| Claim | Property |
|---|---|
| **The promise** ([SPEC section 6](SPEC.md#the-promise)): without an alarm | |
| - the frame is valid exactly if it was | `valid` |
| - it leaves whole | `whole`, `lost` |
| - only named bits and the last WIDTH covered bits differ, and parity bits that follow from them | `local`, `parity` |
| The correction always equals the damage done: receiver checksum over the input, xor the same over the output, equals S | `honest` |
| With no edits, every bit leaves as it came | `clean` |
| A release pays the correction out in full (polynomial left-aligned, as the spec requires) | `paying`, `settled` |
| Symbols leave in the order and with the value they entered; framing is never touched | `order`, `same`, `plain` |
| The level a lane drives is exactly the bit that left its edit stage, until the next one leaves | `level`, `hold`, `first_half`, `second_half` |
| Bytes to transmit leave their two-byte buffer in order and unchanged | `border` |
| Edits cannot change when anything leaves: two lanes with the same input and unrelated edits, releases and reads stay in step | `lane_timing.v` |
| A thread's registers, flags and pc change only in its own slot | `own` |
| Only its owner can configure a lane, give it bytes or take its tap entries | `owner0`, `owner1` |
| A pin changes only when a thread that may use it names it in the action it fires | `fence` |
| A pad shows lane 0, else lane 1, else the threads, then open drain | `drain`, `pad` |
| An alarm reaches the host port, and stays until the host writes a 1 to it | `passed_on`, `kept` |
| A program write from the host lands where it was sent, or is refused; a lost queue word is reported | `where`, `told` |

**The proofs can fail.** 37 planted bugs each stop the matching proof from going through; 16 of them concern the checksum, the promise or the alarm. Cover checks confirm that the interesting cases really happen, for example a frame that leaves valid although a program changed bits nobody named, which only the alarm shows.

Limits: the proofs use a synchronous view of reset, and treat the falling-edge input samples as arbitrary values. `own` covers registers, flags, the loop counter and pc, not the shared data memory or queues, which threads share on purpose. The host port proof assumes SPI edges at least three clocks apart, and a core that answers its requests as the RTL does. No proof covers the recovery of bits from the wire, the second pin of a pair, or the threads' arithmetic, timers and events; sections 2 to 4 test them.

## 2. Model against RTL

`python test/cosim/cosim.py 400 4000` runs random programs on the RTL and on a Python model written from the spec, while a random host starts and stops threads, fills and empties queues and reads and writes both memories. Every register, flag, pc, timer, queue level and pin must match on every clock. The lanes are not in this model; sections 1, 3 and 4 cover them.

`python test/asm_fuzz.py` checks the assembler: 50,000 random instructions against a second encoder written from the spec, and 36 faulty programs that it must refuse.

## 3. Random frames through a lane

`test/lane/run.sh` compiles one lane with Verilator and sends it random frames with random settings: both line codes, clock error, jitter, inverted pins, every checksum width, random polynomials, overlapping and late edits, corrections at the end or in the wrong place, breaks and wrong parity. A reference written from the spec says what must come out: every bit, the exact length of every cell, tap entries, positions, flags and the alarm.

One run: 9,029 Manchester and 8,992 async frames passed through, 9,076 sent, 4,500 Ethernet frames with 53,032 edits written while they pass. No difference.

## 4. Tests at the pins

`test/run.sh all`. These load firmware through the SPI port of the full chip. The decoders share no code with the chip.

| Test | Judged by |
|---|---|
| Ethernet rewrite, tail mode, send, receive | Own Manchester decoder, zlib, scapy. The rewriter also with a clock 200 ppm off and every edge up to 13.5 ns early or late, the most that 802.3 (14.3.1.3.1) asks a receiver to accept. With `JITTER=16` in front of the command it still passes, with 20 it fails |
| Link pulses between frames | 100 ns wide; 40 of 40 frames that begin just before, during or after one arrive valid |
| Ordinary network traffic through the rewriter: ARP, IPv6, ICMP, TCP, VLAN, fragments and others, some with the port number at the same place | Every bit passes unchanged, and no alarm |
| Limit check on orders (`eth_limit.s`) | Orders above the limit, unreadable prices and fragments arrive with one byte inverted and a bad checksum, also if noise had flipped any one bit of that byte. Had it flipped all eight, only the alarm would tell. All else passes unchanged |
| Programs that break the promise: correction in the wrong place, never paid, frame given up, replaced or run dry | Own Manchester decoder and zlib, and the alarm at the pin and in the host port |
| Modbus rewrite | Own UART decoder, parity, CRC check value `0x4B37` |
| UART | Majority-vote decoder, sender 2% slow |
| SPI controller in modes 0 to 3, target in mode 0 | Slave model with setup-time check; target up to 3.75 MHz |
| I2C | Controller, at 100 and 400 kHz: setup, hold, data-valid, clock and bus-free times, clock stretching, repeated START, NACK. Target, at 400 kHz: data, acknowledge, repeated START, SDA delay |
| USB low speed | Independent NRZI and stuffing, device up to 1.5% fast or slow, CRC16 |
| CAN | Node that checks stuffing and CRC-15, acknowledges, stays silent, or wins arbitration |
| JTAG, SWD, 1-Wire, WS2812 | State machine models of each device |
| Host port, board driver and the script for the first power-up (`sw/board/bringup.py`) | Memories, refusals, broken and long transfers, races, replacing one thread while another keeps exact time, one program after another |
| Eight held-out protocols | Decoders written from each protocol's description |
| Twelve protocols of the [second draw](../trial/README.md), `test/run.sh trial` | sigrok's decoders, unmodified. Times measured against each standard or data sheet |

NEC and RC5 are simulated with time compressed eight times. In the second draw, two infrared codes run ten times faster and the PT2262 sixteen times.

`node web/test.mjs` compares the [browser version](../web/README.md) with Icarus Verilog, on all outputs at every clock edge, and its assembler with `sw/ssasm.py` on 13,000 random and altered programs.

## 5. Would the checks notice a fault?

`python test/mutate.py 100 41` plants 100 random small faults in the RTL, one at a time, and runs the checks above on each. 41 is the seed; [test/faults](../test/faults/) lists every fault and what caught it. Each survivor was then examined.

| Seed | Caught at first | The survivors |
|---|---|---|
| 41 | 93 of 100 | Five showed gaps in the tests, closed since. One shows only with a GAP that the specification forbids. One changes nothing that can be seen |
| 42, after closing those | 95 of 100 | Two gaps, closed since. One starts the clock recovery 4 ns late, which it tolerates. Two change a value in an idle lane that is written again before it is used |
| 43, after closing those | 93 of 100 | Five gaps, closed since. One is caught by a test that this script did not run, and now does. One changes a filler bit that never reaches the wire |

So 281 of 300 at first. The rate does not rise from round to round, because every round finds places that no earlier one touched. Expect about one small fault in twenty to pass the tests of a design like this one. Two earlier rounds, on the RTL of 18 December, caught 91 and 89 (journal, 16 and 21).

## 6. After layout

**The final gates are the same circuit as the RTL.** `scripts/same_circuit.sh gds/netlist.v.gz` cuts both open at their registers and memories and lets ABC prove that all 11,538 signals in front of them and at the pins are the same functions: next values, resets, clocks and memory inputs. Synthesis renamed, inverted, recoded or dropped a few of the 3,754 registers; the script pairs them, and a wrong pair can only make the proof fail. The two memories are closed boxes. As a control, `scripts/same_circuit.sh gds/netlist.v.gz 100` changes one random gate, 100 times over: all 100 are reported.

So the proofs of section 1 also hold for the gates, and LVS ties those to the drawn layout.

**Tests on the gates.** `scripts/gl_test.sh` runs the tests at the pins on the final netlist, with the PDK's cell models (in `~/asic/pdk`). After `gunzip -k gds/netlist.v.gz`, `scripts/gl_test.sh gds/netlist.v test_eth:rewrite` runs one of them. All 61 that need nothing but the pins pass. The other three look at registers inside the RTL.

All this checks logic, not delays. Delays are covered by static timing at all three corners. See [PHYSICAL.md](PHYSICAL.md) for LVS, DRC and precheck.

## What is not verified

- No hardware run, so no measured pad delays. The 0.2 us delay excludes the pads and Tiny Tapeout's multiplexer (about 10 ns, their estimate). The [FPGA build](../fpga/README.md) meets 60 MHz and passes its own simulation, but no board has run it yet.
- No real Ethernet, USB or CAN equipment has been connected. One thing to watch there: the pulse that ends an Ethernet frame lasts up to 4.5 bit times at the pin, which is as long as it may be.
- Glitches on the pads during power-up were not studied.
