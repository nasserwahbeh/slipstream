# Slipstream specification

This document is normative. The RTL (`src/`) and the reference model (`sw/ssmodel.py`) are both written from it.

## 1. Overview

- Four hardware threads share one pipeline in strict rotation. Thread `t` has one **slot** every 4 clocks, whatever the others do.
- Program memory: 512 x 32 SRAM, shared. Data memory: 1024 x 16 SRAM, shared.
- Two **lanes** move bits between a wire or a byte queue and a wire, and can edit them on the way.
- A host loads programs over SPI.

## 2. Pins

| Index | Input | Output |
|---|---|---|
| 0-7 | `uio[0..7]` | `uio[0..7]` |
| 8-12 | `ui[3..7]` | `uo[2..6]` |
| 13 | reads 0 | `uo[7]` |

Host SPI: `ui[0]` SCK, `ui[1]` MOSI, `ui[2]` CS_n, `uo[0]` MISO. `uo[1]` is the interrupt.

Inputs pass two flip-flops (`s2`). `s3` is `s2` one clock later. An edge exists in the clock where `s2 != s3`.

Each pin has a value and an enable bit. A pin in the open-drain mask never drives high: it drives low when its value is 0 and floats when its value is 1. After reset all enables are 0. A thread can change only pins in its host-set `PINMASK`.

## 3. Thread state

`r0`-`r7` (16 bit), `pc` (9), flags `Z` and `C`, loop counter `lc` (8), tick generator, event detector, one **armed** pin action, one pending input bit.

### Tick generator
`cnt` counts down each clock while `PERIOD != 0`. When `cnt == 0` the clock is a **tick**, and `cnt` reloads with `PERIOD - 1`, plus 1 when the 8-bit fraction accumulator overflows after adding `FRAC`. A *phase load* sets `cnt = PHASE - 1` and the accumulator to 0, and clears the pending tick. A tick that finds nothing armed for it sets `tpend`.

### Event detector
`EVT` selects one input pin. Edge `e` is rising and `n` is falling (swapped when `pol` = 1). Each sets a sticky flag (`epend`, `npend`) unless an armed action consumes it in that clock. Writing `EVT` clears both. With `auto` = 1 every `e` edge also does a phase load (without clearing `tpend`); with `both` = 1, every edge does. `ETIME` records the free-running 16-bit clock counter at the last edge.

### Armed actions
Every `PIN` instruction goes through the armed register. It **fires** in the first clock, after the one that issued it, where its condition holds:

| sync | Condition |
|---|---|
| `0` | always |
| `1` `.t` | tick, or `tpend` set |
| `2` `.e` | `e` edge, or `epend` set |
| `3` `.n` | `n` edge, or `npend` set |

Firing consumes the pending flag. Outputs pass one final register, so a pad changes two clock edges after the firing clock begins. An input action samples `s2` in the firing clock. If a `.t` action fires because of `tpend`, the sticky `LATE` flag is set: it happened after its time.

## 4. Instructions

32 bits, opcode in `[31:28]`. One slot each unless noted. Unused bits are 0.

| Op | Name | Fields | Effect |
|---|---|---|---|
| 0 | `PIN` | sync`[27:26]` A`[25:22]` actA`[21:19]` B`[18:15]` actB`[14:12]` r`[11:9]` msb`[8]` sh`[7]` p`[6]` loop`[5]` off`[4:2]` | See below |
| 1 | `WAIT` | pin`[25:22]` level`[21]` tmo`[20]` n`[15:0]` | Stay until `s2[pin] == level` (Z=0). With tmo, give up after n+1 slots (Z=1) |
| 3 | `ALU` | rd`[27:25]` rs`[24:22]` f`[21:18]` i`[17]` imm`[15:0]` | rd = f(rd, i ? imm : rs) |
| 4 | `JMP` | cond`[27:24]` pin`[19:16]` addr`[8:0]` | Branch |
| 5 | `JAL` | rd`[27:25]` addr`[8:0]` | rd = pc+1, jump |
| 6 | `JR` | rs`[24:22]` | pc = rs |
| 7 | `LD` | rd`[27:25]` rs`[24:22]` imm`[9:0]` | rd = dmem[rs+imm]. Two slots |
| 8 | `ST` | rd`[27:25]` rs`[24:22]` imm`[9:0]` | dmem[rs+imm] = rd |
| 9 | `PUSH` | rs`[24:22]` dst`[21:19]` | 0-3: that thread's queue, 4: host queue. Waits while full |
| 10 | `POP` | rd`[27:25]` | Take from own queue. Waits while empty |
| 11 | `LPUT` | rs`[24:22]` lane`[21]` | Byte to a lane. Waits while the lane's byte buffer is full |
| 12 | `LGET` | rd`[27:25]` lane`[21]` | Next entry from a lane. Waits while empty |
| 13 | `CFG` | idx`[27:22]` rs`[21:19]` i`[17]` imm`[15:0]` | Configuration write |
| 14 | `GET` | rd`[27:25]` idx`[24:19]` | Status read |
| 15 | misc | sub`[27:24]` rs`[21:19]` i`[17]` imm`[15:0]` | 0 `NOP`, 1 `HALT`, 2 `TRST` phase load, 3 `IRQ`, 4 `LC` load loop counter, 5 `CLR` clear flags and pending events |

Opcode 2 halts the thread and sets `ILL`.

**PIN actions:** 0 none, 1 low, 2 high, 3 toggle, 4 `out` data bit, 5 `outn` inverted data bit, 6 `in` sample, 7 release (enable = 0). Actions 1-5 also set the enable. The data bit is `r[15]` if msb else `r[0]`, read at issue; `sh` then shifts r one place (left if msb, else right, filling with 0). At issue, `out`/`outn` set C to the data bit. `in` shifts the sample into r when it completes (msb: in at bit 0, else at bit 15) and sets C. If both actions are `in`, A is used. `p`: a phase load happens when the action fires. `loop`: at issue `lc` decrements, and if the result is not 0, `pc = pc - off`.

**ALU functions:** 0 mov, 1 add, 2 sub, 3 and, 4 or, 5 xor, 6 shl, 7 shr (by b`[3:0]`), 8 cmp (sub, no write), 9 crc: `rd = (rd<<1) ^ ((rd[15]^C) ? b : 0)`, 10 rcl, 11 rcr (rotate through C; b ignored), 12 swap bytes of b, 13 tst (and, no write), 14 adc, 15 rev (bit-reverse b). Z follows the result. C: add/adc carry out; sub/cmp 1 when rd >= b; rcl/rcr the bit shifted out; others leave it.

**JMP conditions:** 0 always, 1 z, 2 nz, 3 c, 4 nc, 5 pin high, 6 pin low, 7 decrement `lc` and branch if not 0, 8 own queue not empty, 9 host queue not full, 10/11 lane 0/1 has an entry, 12/13 lane 0/1 frame active, 14/15 lane 0/1 can take a byte.

### Stalls
A stalled instruction is retried in the thread's next slot and has no effect until then.

- **Input result pending:** the result is written in the next slot. A `PIN` that does not itself write a register issues in that same slot and sees the new value. Anything else waits one slot.
- **Input action still armed:** everything waits.
- **Other action still armed** (and not firing in this clock): `PIN`, `WAIT`, `JMP` on a pin, `CFG`, `GET` and misc wait. Everything else runs.

So pin actions can be 4 clocks apart.

### Configuration and status

| idx | CFG | GET |
|---|---|---|
| 0 | PERIOD (also phase load with PHASE) | free-running clock counter |
| 1 | FRAC | flags: 0 LATE, 1 OVR (edge while its flag was already set), 2 ILL |
| 2 | PHASE | ETIME |
| 3 | EVT: pin`[3:0]` pol`[4]` auto`[5]` both`[6]` | input pins `s2[12:0]` |
| 4 | open-drain mask for `uio` (only bits in PINMASK change) | thread number |
| 16+ / 32+ | lane 0 / lane 1 registers (ignored unless the thread owns the lane) | lane status |

## 5. Lanes

A lane turns a source (a pin or the byte queue) into **symbols**, passes them through a 48-entry FIFO, edits them, and sends them to a pin. A symbol is a bit and a kind: *covered* (counted, editable, in the checksum), *parity*, *framing* or *check* (a transmitted checksum bit).

| Offset | CFG | GET |
|---|---|---|
| 0 | MODE | status: 0 active, 1 LATE edit, 2 overflow, 3 DIRTY (frame ended with a correction pending), 4 LOCKED (write refused), 5 underrun |
| 1 | PINS: in`[3:0]` out`[7:4]` aux`[11:8]` auxmode`[13:12]` (0 none, 1 complement, 2 enable) | input position |
| 2 | PER: clocks per bit | output position |
| 3 | PFRAC: 1/256 clocks | R low |
| 4 | GAP: idle clocks that end an async frame | R high |
| 5 | SOF: pattern`[7:0]` mask`[15:8]` | S low |
| 6 | LAG: symbols held | S high |
| 7, 8 | POLY low, high, left-aligned in 32 bits | |
| 9 | WIDTH of the checksum | |
| 10 | EPOS: position`[13:0]` xor`[15]` | |
| 11 | EDAT: value`[7:0]` mask`[15:8]`; queues the edit | |
| 12 | FPOS: release the correction starting at this position | |
| 13 | CMD: 0 end transmit frame with checksum, 1 clear sticky flags, 2 end transmit frame without | |

MODE: 0 enable, 1 async (else Manchester), 2 retime, 3 tail, 4 source is the byte queue, 5 tap to thread, 6 drive pins, 7 invert in, 8 invert out, 9 parity bit, `[13:10]` data bits per async character, 14 transmit checksum starts at all ones, 15 transmit checksum inverted.

MODE, PINS, PER, PFRAC, GAP, SOF, LAG, POLY and WIDTH cannot change while a frame is active.

**Manchester source.** 1 is low then high. The pin is sampled on both clock edges. The lane tracks the middle of each cell with a phase counter in quarter clocks. An edge from PER/4 before to 3 clocks after the expected middle is taken as the mid-cell edge and moves the phase by an eighth of its error; other edges are cell boundaries and ignored. The bit is the level after the edge, decided 3 clocks after mid-cell, so input jitter does not reach the output. Locking needs four good intervals. A cell without a mid-cell edge ends the frame.

**Async source.** A falling edge starts a character; bits are sampled mid-cell. The frame ends after GAP idle clocks.

**Start of frame.** Covered symbols begin after the last 8 bits match SOF under its mask. A mask of 0 covers from the first data bit.

**Tap.** Every 8 covered bits (or every async character) give one entry. The end of a frame gives an entry with bit 15 set.

**Output.** *Follow* (retime 0): a symbol leaves when a new one enters and more than LAG are held. *Retime*: once more than LAG are held, one leaves every PER clocks.

## 6. Editing and the checksum

For each covered symbol with input bit `b`, the lane picks an error bit `e` and sends `b ^ e`.

- **Edit queue:** 4 entries of (position, mask, value, xor). For masked bits, `e = value ^ b` (set) or `e = value` (xor). An entry whose first bit has already left when it reaches the head is dropped **whole** and `LATE` is set.
- **Correction `S`** (32 bits, zero at frame start): `S = (S << 1) ^ ((S[31] ^ e) ? POLY : 0)`.
- **Release:** for WIDTH covered symbols, `e = S[31]` and `S = S << 1`. Edits are ignored meanwhile. Release starts at FPOS, or in tail mode when the input has ended and exactly WIDTH symbols remain.

`S` depends only on which bits were flipped. The release can sit on the checksum field, or on any WIDTH consecutive don't-care bits after the edits.

**The guarantee.** Let A and B be the checksum registers of any receiver using POLY, run over the covered input and output bits. At all times `A ^ B == S`. So:

1. Once the correction is fully released, the output frame is valid **exactly when** the input frame was. A damaged frame stays damaged.
2. If it was never released, `S != 0`, so a valid frame comes out invalid and is rejected.
3. With no edits, output bits equal input bits.

This holds for every program, because edits are unconstrained in the proof.

**What it does not cover:** checksums that are not linear over XOR (IP and TCP ones'-complement sums), line codes whose length depends on the data (bit stuffing), and encrypted or authenticated traffic.

**Transmit.** With the byte queue as source, `S` runs over the data and the release appends the checksum, using the same hardware.

## 7. Host port

SPI mode 0, at most clk/8. First two bytes: write`[15]`, space`[14:12]`, address`[11:0]`. Then 16-bit words, most significant bit first. Reads have one dummy byte after the address. The address increments per word except in space 3.

| Space | Contents |
|---|---|
| 0 | Program memory, two halves per word, low half first. Accessible only in slots of halted threads |
| 1 | Data memory, in clocks where no thread uses it |
| 2 | Registers |
| 3 | Queues: write address t pushes to thread t; reads alternate header {valid, thread`[13:12]`} and data, and the data read pops |

| Reg | Contents |
|---|---|
| 0 | RUN bits `[3:0]`. A 0 to 1 change starts the thread at ENTRY with its state cleared |
| 1 | status: halted`[3:0]`, irq`[4]` (write 1 clears), host queue count`[11:8]`, host write refused`[12]` |
| 2 | queue full bits`[3:0]`, queue empty bits`[7:4]` |
| 3 | ID `0x5353` |
| 4-7 | ENTRY |
| 8-11 | PINMASK `[13:0]` |
| 12 | lane owner: lane 0`[1:0]`, lane 1`[3:2]` |
| 16-19 | pc |
