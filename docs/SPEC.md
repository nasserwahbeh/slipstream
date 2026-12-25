# Slipstream specification

This document is normative. The RTL (`src/`), the reference model of the threads (`sw/ssmodel.py`) and the reference for the lanes (`test/lane/lane_tb.h`) are written from it.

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

Host SPI: `ui[0]` SCK, `ui[1]` MOSI, `ui[2]` CS_n, `uo[0]` MISO. `uo[1]` is high while an interrupt or a lane's alarm waits for the host (section 7, status bits 4, 13 and 14).

Inputs pass two flip-flops (`s2`). `s3` is `s2` one clock later. An edge exists in the clock where `s2 != s3`.

Each pin has a value and an enable bit. After reset both are 0, so the `uio` pins float and the `uo` pins, which have no enable, are low until a program sets them. A pin in the open-drain mask never drives high: it drives low when its value is 0 and floats when its value is 1.

A thread can change only pins in its host-set `PINMASK`. If two threads change a pin in the same clock, the lower thread number wins. A lane that drives takes its output pins over from the threads, if its owner's `PINMASK` allows them; lane 0 wins over lane 1. When it stops driving, the pin shows what the threads last wrote.

## 3. Thread state

`r0`-`r7` (16 bit), `pc` (9), flags `Z` and `C`, loop counter `lc` (8), tick generator, event detector, one **armed** pin action, one pending input bit. Starting a thread clears all of it except `r0`-`r7` and `ETIME`.

### Tick generator
`cnt` counts down each clock while `PERIOD != 0`. When `cnt == 0` the clock is a **tick**, and `cnt` reloads with `PERIOD - 1`, plus 1 when the 8-bit fraction accumulator overflows after adding `FRAC`. A *phase load* sets `cnt = PHASE - 1` (0 if `PHASE` is 0) and the accumulator to 0, and clears the pending tick. A tick that finds nothing armed for it sets `tpend`.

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

Opcode 2 halts the thread and sets `ILL`. The assembler fills unused words between threads with it, so a thread that runs off its end stops.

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
| 16+ / 32+ | lane 0 / lane 1 registers | lane status |

A thread that does not own a lane cannot reach it: `CFG` and `LPUT` do nothing, `GET` gives 0, `LGET` gives `0x8000` at once and the `JMP` conditions are false.

## 5. Lanes

A lane turns a source (a pin or the byte queue) into **symbols**, passes them through a 48-entry FIFO, edits them, and sends them to a pin. A symbol is a bit and a kind: *covered* (counted, editable, in the checksum), *parity*, *framing* or *check* (a transmitted checksum bit).

| Offset | CFG | GET |
|---|---|---|
| 0 | MODE | status, see below |
| 1 | PINS: in`[3:0]` out`[7:4]` aux`[11:8]` auxmode`[13:12]` (0 none, 1 complement, 2 enable) | input position: covered bits seen |
| 2 | PER: clocks per bit | output position: covered bits sent |
| 3 | PFRAC: 1/256 clocks | R low |
| 4 | GAP: idle clocks that end an async frame | R high |
| 5 | SOF: pattern`[7:0]` mask`[15:8]` | S low |
| 6 | LAG: symbols held | S high |
| 7, 8 | POLY low, high, left-aligned in 32 bits | |
| 9 | WIDTH of the checksum | |
| 10 | EPOS: position`[13:0]` xor`[15]` | |
| 11 | EDAT: value`[7:0]` mask`[15:8]`; queues the edit | |
| 12 | FPOS: release the correction starting at this position | |
| 13 | CMD, see below | |

MODE: 0 enable, 1 async (else Manchester), 2 retime, 3 tail, 4 source is the byte queue, 5 tap to thread, 6 drive pins, 7 invert in, 8 invert out, 9 parity bit, `[13:10]` data bits per async character, 14 transmit checksum starts at all ones, 15 transmit checksum inverted.

MODE, PINS, PER, PFRAC, GAP, SOF, LAG, POLY and WIDTH cannot change while the lane is active. An accepted write to MODE starts the lane afresh, like an abort.

| Status bit | Meaning |
|---|---|
| 0 active | A frame is in the lane, or a byte waits to be sent |
| 1 LATE | An edit came too late, or the frame ended before it. It was dropped whole |
| 2 overflow | The FIFO was full (this ends the frame), or an edit or tap entry found its queue full and was lost |
| 3 DIRTY | A frame ended with a correction pending |
| 4 LOCKED | A configuration write was refused because the lane was active |
| 5 underrun | Retime mode ran out of symbols (this ends the frame), or a transmit byte came too late |
| 6 EARLY | The correction was paid out before the end of the frame |

Bits 1 to 6 stay set until the program clears them.

| CMD bit | Effect |
|---|---|
| 0, 2 | End the frame being sent, with (0) or without (2) checksum. Ignored if nothing is queued or being sent. Bytes written afterwards wait for the next frame |
| 1 | Clear status bits 1 to 6 |
| 3 | Abort: drop the frame, queued bytes, edits and tap entries. The output goes idle. Configuration stays |

A lane is not tied to the life of its owner: it keeps running when the thread stops. A program therefore begins with `cfg l0.cmd, 10` and `cfg l0.mode, 0`, which work whatever the lane was doing.

**Manchester source.** 1 is low then high. The pin is sampled on both clock edges. The lane tracks the middle of each cell with a phase counter in quarter clocks. An edge from PER/4 before to 3 clocks after the expected middle is taken as the mid-cell edge and moves the phase by an eighth of its error; other edges are cell boundaries and ignored. The bit is the level after the edge, decided 3 clocks after mid-cell, so input jitter does not reach the output. Locking needs four good intervals. A cell without a mid-cell edge ends the frame. PER is 6 to 10922. Reception ignores PFRAC: round a fractional bit time up. A sender may be slow by about 0.25/PER at most, so 4% at PER 6 and 0.4% at PER 60.

**Async source.** A falling edge starts a character; bits are sampled mid-cell. The frame ends after GAP idle clocks. PER is at least 2, and GAP at least PER: with less, a character that follows directly is lost. For three clocks after GAP expires a start edge is missed. A character has 1 to 14 data bits, or 1 to 13 with parity. A character whose stop bit is low is a break; it passes in follow mode, up to half a bit shorter.

**Start of frame.** Covered symbols begin after the last 8 bits match SOF under its mask. A mask of 0 covers from the first data bit. The 8 bits start as zeros, so a pattern that begins with zeros can match early.

**Tap.** Every 8 covered bits, or every async character, give one entry, first bit in bit 0. Characters shorter than 8 bits are left-aligned: shift right by 8 minus their length; the bits below are left over. Of longer ones the last 8 bits are seen. The end of a frame gives an entry with bit 15 set, bit 1 LATE and bit 0 overflow as known when the last bit came in. The final status is in status bits 1 to 6 once `active` is 0.

**Output.** *Follow* (retime 0): a symbol leaves when a new one enters and more than LAG are held. *Retime*: once more than LAG are held, one leaves every PER clocks. LAG is 0 to 47. On async lines, follow needs LAG 0 or a whole number of characters, and retime needs LAG x PER above GAP, or it runs dry before the end is noticed.

**Between frames** the output is high; with aux mode 1 both pins are low. After the last cell of a Manchester frame the line first stays high: at PER 6, 4.5 bit times from the last rising edge if the last bit was 1, and 3.8 if it was 0. Ethernet marks the end of a frame this way, with 2.5 to 4.5 bit times ([US 6,222,852](https://patents.google.com/patent/US6222852B1/en)). MODE bit 8 inverts all of this.

## 6. Editing and the checksum

For each covered symbol with input bit `b`, the lane picks an error bit `e` and sends `b ^ e`.

- **Edit queue:** 4 entries of (position, mask, value, xor). For masked bits, `e = value ^ b` (set) or `e = value` (xor). An entry whose first bit has already left when it reaches the head is dropped **whole** and `LATE` is set. Edits and FPOS belong to the frame in the lane, or to the next one if the lane is idle; what is left at the end of a frame is dropped.
- **Correction `S`** (32 bits, zero at frame start): `S = (S << 1) ^ ((S[31] ^ e) ? POLY : 0)`.
- **Release:** for WIDTH covered symbols, `e = S[31]` and `S = S << 1`. Edits are ignored meanwhile. Release starts at FPOS, or in tail mode when the input has ended and exactly WIDTH covered symbols remain.

`S` depends only on which bits were flipped. A parity bit is flipped if an odd number of bits of its character were. Framing never changes. `R` is the checksum register of a receiver over the covered input bits, starting with ones in its top WIDTH bits.

**Invariant.** Let A and B be the checksum registers of any receiver using POLY, run over the covered bits that came in and the covered bits that left. At all times `A ^ B == S`.

### The promise

A frame that a lane passes on

1. leaves whole: every symbol that came in goes out, in order;
2. differs from what came in only in bits that an accepted edit named, in its last WIDTH covered bits, and in the parity bits of characters that changed;
3. is valid exactly if it was valid when it came in.

If any of the three fails, the lane raises its **alarm**. The host port keeps it, and holds `uo[1]` high, until the host clears it (section 7); no instruction can. There are three causes: the frame ended with a correction pending, it went on after the correction was paid out, or something that came in was dropped (an abort, a full FIFO, or retime mode running dry).

Both sentences are proved for every program, configuration, input signal and frame length, except the last register in front of `uo[1]`, which is tested.

**What the promise does not say**

- *Valid* means valid for the checksum the program set up. With a wrong POLY, WIDTH or start of frame it says nothing about the real one.
- *Came in* means the bits as the lane recovered them from the wire.
- The lane cannot know whether the program named the right bits.
- An edit that comes too late, or finds the queue full, is dropped whole, but the other edits of the frame still happen. A field that takes several edits can then leave half changed, with a valid checksum and without an alarm. Only status bits 1 and 2 tell. `eth_rewrite.s` therefore decides 8 bytes ahead and sends the status of each frame to the host, unless the host's queue is full.
- It is about the bits a lane sends, not about the signal. With the wrong polarity (MODE bit 8), pin or PER at the output a good frame leaves unreadable, and no alarm comes.
- Positions count modulo 16384. In frames above 2048 bytes an edit names its position in each stretch of that length.
- The alarm tells what happened; it does not hold the frame back. The receiver may already have accepted it.
- A correction may also be paid into any WIDTH don't-care bits after the edits, such as padding. The frame is then valid with its checksum untouched, and the alarm is raised, because the lane cannot tell that nobody cares about those bits.
- A pin is the lane's only while section 2 gives it to the lane: MODE bit 6 set, allowed by the owner's `PINMASK`, not taken by lane 0 (for lane 1), not in the open-drain mask.

**What cannot be edited this way:** checksums that are not linear over XOR (IP and TCP ones'-complement sums), line codes whose length depends on the data (bit stuffing), and encrypted or authenticated traffic.

**Transmit.** With the byte queue as source, `S` runs over the data and the release appends the checksum, using the same hardware. Manchester sends exactly WIDTH bits. Async fills the last character with bits equal to MODE bit 15. The promise is not about frames the chip sends by itself.

## 7. Host port

SPI mode 0, at most clk/8 for writes and clk/10 for reads, whose data changes up to three clocks after the falling edge. First two bytes: write`[15]`, space`[14:12]`, address`[11:0]`. Then 16-bit words, most significant bit first. Reads have one dummy byte after the address. The address increments per word except in space 3.

| Space | Contents |
|---|---|
| 0 | Program memory, two halves per word, low half first. Accessible only in slots of halted threads: while all four run, a write is refused and a read gives old data |
| 1 | Data memory, in clocks where no thread uses it |
| 2 | Registers |
| 3 | Queues: write address t pushes to thread t; reads alternate header {valid`[15]`, thread`[13:12]`, entries`[3:0]`} and data, and the data read pops |

| Reg | Contents |
|---|---|
| 0 | RUN bits `[3:0]`. A 0 to 1 change starts the thread at ENTRY with its state cleared (section 3). A 1 to 0 change stops it and cancels its armed action |
| 1 | status: halted`[3:0]`, irq`[4]`, host queue count`[11:8]`, host access refused`[12]`, alarm of lane 0`[13]` and lane 1`[14]`. Writing 1 clears bits 4, 12, 13 and 14 |
| 2 | queue full bits`[3:0]`, queue empty bits`[7:4]` |
| 3 | ID `0x5353` |
| 4-7 | ENTRY |
| 8-11 | PINMASK `[13:0]` |
| 12 | lane owner: lane 0`[1:0]`, lane 1`[3:2]` |
| 16-19 | pc |

Every other register and space reads 0 and ignores writes. Register addresses repeat every 32.

Stopping a thread leaves its pins, its lanes, the open-drain mask, the queues and `r0`-`r7` as they are. `sw/board/clean.s` resets all of them in 28 words; the board driver runs it before it loads a program.
