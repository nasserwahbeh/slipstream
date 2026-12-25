# Tests

| Command | What it does | Time with 32 threads |
|---|---|---|
| `scripts/check_all.sh` | All of the checks below but the last two, and lint | 7 min |
| `python formal/run.py` | 4 proofs and a cover check with two solvers each, 37 planted bugs that must break a proof | 20 s |
| `python test/cosim/cosim.py 400 4000` | Random programs and host traffic, model against RTL on every clock | 25 s |
| `test/lane/run.sh 1500` | Random frames through one lane, against a reference | 25 s |
| `python test/asm_fuzz.py` | The assembler against a second encoder, and faulty programs it must refuse | 5 s |
| `test/run.sh all` | Firmware on the whole chip, judged at the pins | 2 min |
| `test/run.sh trial` | The [second draw](../trial/): protocols judged by sigrok's own decoders | 4 min |
| `python test/mutate.py 100 41` | 100 random faults in the RTL: how many do the checks notice? | 10 min |
| `scripts/same_circuit.sh gds/netlist.v.gz` | A proof that the final gates and the RTL are the same circuit. Needs the PDK | 20 s |

One test: `test/run.sh test_eth:rewrite`. The Tiny Tapeout workflows run `make` here, which uses the short list in `test.py`.

[docs/VERIFICATION.md](../docs/VERIFICATION.md) says what each check shows and what it does not.

| File | Contents |
|---|---|
| `bench.py` | SPI host, pads with pull-ups, waveform sources, Manchester decoder. Knows nothing about the chip's insides |
| `test_eth.py` | Live Ethernet: rewrite, ordinary traffic, limit check, link pulses, tail mode, send, receive, clock error and jitter |
| `test_proto.py`, `test_more.py` | The other protocols, lane flags |
| `test_heldout.py` | Eight protocols drawn after the hardware was frozen, see [heldout/](../heldout/) |
| `test_robust.py` | Misuse and rare moments: programs that break the promise, aborts, races, broken transfers |
| `test_host.py`, `test_board.py` | The host port, and the board driver and its first script against the simulated chip |
| `cosim/`, `lane/` | Random tests against references |
| `sram_model/` | IHP's own SRAM model |
