# A second draw, from somebody else's list

The [first draw](../heldout/CHANGES.md) used a list that I wrote myself. This one takes that choice away from me:

| | First draw | This draw |
|---|---|---|
| Who wrote the list | I did | The sigrok project: its protocol decoders at commit `71f4514` |
| What was left out | What I thought impossible | Only what four rules in [pool.py](pool.py) remove: layers above another decoder, sigrok's own "Util" helpers, more than eight wires, and what the chip had already done. 44 remain in [pool.txt](pool.txt) |
| What picks | A hash of the chip | [drand](https://drand.love), a public random number that did not exist when this page was pushed |
| Who judges | My decoders | sigrok's own decoder, unmodified |

## Rules, fixed before the draw

1. drand's default network, round **6758816**, published on 25 December 2026 at **10:45:00 UTC**, picks twelve names: `python trial/draw.py`. GitHub's clock shows that this page was pushed earlier: see the start time of the workflow runs for the commit that added it.
2. The hardware does not change. `src/` stays as it is in that commit.
3. A protocol passes if one program, written after the draw, sends a message at the protocol's normal speed through the pins of the complete chip in simulation, and sigrok's decoder reads exactly that message from the recorded pins without a warning.
4. Where two sides talk, the chip plays the side that starts, and the test models the other one.
5. A message that lasts longer than 50 ms is simulated faster by a whole factor, which is stated, and the recording is stretched back before sigrok reads it.
6. Every result is reported here, also a failure, with the reason. Protocols that this chip cannot do count as failures.

## Result

Not drawn yet.
