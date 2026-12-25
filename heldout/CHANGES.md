# The held-out draw, and every hardware change since

**What was done.** `pool.txt` lists 20 protocols that the chip was not designed for. The SHA-256 of the hardware description then picked eight of them (`draw.py`, result in `DRAW.txt`). Seven got a program of their own; MIDI output is `firmware/uart.s` at 31,250 baud. All eight worked without a change to the hardware.

**How much this proves.** It shows that the chip is general enough for eight protocols that nobody picked by hand. It is weaker evidence than a trial run by someone else:

- The author of the chip chose the pool, so it holds protocols that were expected to be possible.
- The hardware was already frozen when the list was committed. The commit with the list (`ed9d102`) and the commit with the draw (`d229949`) carry the same time. Git shows the order, not that time passed between them.
- The hash picks line numbers (2, 3, 4, 6, 9, 10, 11 and 14), so the same names in another order would have given other protocols.
- The same author wrote the chip, the programs and the tests.

## Hardware changes after the draw

The draw is seeded by commit `d229949` and stays as it was. Later reviews found faults, so the hardware was changed. No change was made for a drawn protocol, none of the eight programs uses a lane, and all eight still pass unchanged.

| Part | Change | Why |
|---|---|---|
| Lane | A transmitted checksum may have any width | With one that did not fill whole characters, sending never ended |
| Lane | *Active* rises when a byte is queued, and bytes written after an end command wait for the next frame | Two short messages in a row were sent as one |
| Lane | Every frame end gives a marker, and the marker waits for room | A program could wait for ever after an underrun or overflow |
| Lane | Tail mode counts covered symbols only | It did not work on asynchronous lines, whose characters have start, parity and stop bits |
| Lane | Second half of a Manchester cell one clock longer when PER is odd | One-clock glitches |
| Lane | A write to MODE starts the lane afresh | It could send one stale byte |
| Lane | A break passes through | The high time after it was lost |
| Lane | *LATE* is also set for edits left over at the end of a frame | They vanished without a word |
| Lane | Status bit *EARLY* and the alarm | See the write-up: the first claim about bad programs was wrong |
| Core | Stopping a thread cancels its armed pin action | A stopped thread could still move a pin once |
| Core | Open-drain gating stands before the last register | Possible short pulse on a shared line |
| Host port | A program write is refused while all four threads run | It could land on the wrong word later |
| Host port | A queue word lost to a race sets *refused* | It was lost without a word |
| Host port | Keeps the alarms, and raises `uo[1]` for them | The host must hear about them |

Names and layout of the source were also cleaned up. Yosys proved that step equivalent to the version before it, before any of the changes above was made.
