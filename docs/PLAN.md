# Slipstream: build plan

Goal: a submission-ready entry by 18 January 2027 whose claims can all be reproduced from the repo.

**Quality bar for every task:** would a senior hardware engineer put their name on it? A task is done only when its check has been *run* and the result is written in [JOURNAL.md](JOURNAL.md). A check that cannot fail does not count, so every proof and key test also gets a planted bug it must catch.

## Tasks and acceptance criteria

| # | Task | Done when |
|---|---|---|
| T1 | Toolchain pinned to the shuttle | LibreLane, the PDK and the precheck, in the versions of shuttle `ttihp27a`, all run locally |
| T2 | Specification | Every instruction, register and timing rule is in `SPEC.md`; RTL and model are both written from it |
| T3 | Assembler and cycle-accurate model | Encode/decode round-trips; bad programs are rejected with a line number |
| T4 | RTL | Verilator lint clean; no latches; every flop that matters is reset |
| T5 | Core check | RTL and model agree on every pin, register and PC, every clock, on 200+ random programs |
| T6 | Protocol firmware | UART TX/RX, SPI modes 0-3, I2C controller at 100 and 400 kHz and I2C target, each judged by a decoder that shares no code with the chip |
| T7 | Stream lane | 10BASE-T transmit, receive and live rewrite; Modbus live rewrite; frames judged by zlib/scapy |
| T8 | Proofs on the real RTL | Checksum honesty, no-edit transparency, thread isolation. Each has a planted bug that makes it fail |
| T9 | Mutation test | Random RTL faults injected; kill rate reported, survivors listed |
| T10 | Physical | 8x4 GDS, LVS match, 0 DRC, setup and hold met at every corner, SRAM powered, precheck passes |
| T11 | Gate level | Protocol tests pass on the post-layout netlist |
| T12 | Held-out protocols | 8 protocols chosen after the RTL is frozen, results reported including failures |
| T13 | Documents | Write-up, datasheet, AI-use statement, one-command reproduction checked from a clean clone |
| T14 | Hardware | FPGA run and video. **Needs a board, so needs a person** |

## Order and stop points

1. T1 to T5 first: nothing else matters if the core is wrong.
2. An early trial layout as soon as the RTL compiles, so timing problems surface before the firmware depends on the design.
3. If 60 MHz fails at the slow corner after two fix attempts, pipeline the lane before touching the clock.
4. RTL freezes when T5 to T8 pass. After that only bug fixes, and each one re-runs everything.

## Known risks

| Risk | Plan |
|---|---|
| Frame length is unknown while forwarding, so the checksum position is too | Two modes: *position* (firmware reads the length from the header) and *tail* (hold the last 38 bits). See SPEC section 6 |
| 60 MHz at the slow corner | SRAM output goes straight to a register; four-cycle pipeline |
| Clock drift between devices | Optional re-timing through the symbol FIFO |
| Rival SPLICE already repairs CRCs in firmware | Credit them. The claim here is speed, tail mode and the proof |
