# SPDX-License-Identifier: Apache-2.0
"""The PT2262 family of remote control encoders, found in radio key fobs and switched sockets. The chip plays the encoder. Its output (uo2)
is the wire that switches the radio transmitter on and off, and what sigrok reads. Nothing answers.

Timing from Princeton's PT2262 data sheet V3.8, pages 4 to 6, in periods of the encoder's oscillator: a pin takes two pulses, each 4 high
and 12 low or 12 high and 4 low, the sync bit is 4 high and 124 low, and a message is a frame of four code words. A resistor sets the
oscillator. The suggested 3.3 megohms give about 10 kHz at 12 V: 0.4 ms for the short pulse, 204.8 ms for a frame. Simulated 16 times
faster."""
import cocotb

from bench import *
from judge import sigrok

SOURCE = '\n' + pathlib.Path(H, '..', 'trial', 'rc_encode.s').read_text()
FASTER = 16
PINS = ['A0', 'A1', 'A2', 'A3', 'A4', 'A5', 'A6/D5', 'A7/D4', 'A8/D3', 'A9/D2', 'A10/D1', 'A11/D0']


@cocotb.test()
async def rc_encode(dut):
    b = Bench(dut)
    await b.up()
    await b.load(SOURCE, T=24000 // FASTER)
    b.rec = []
    messages = '01ff100f110f', 'f0f110fff010'                               # pins A0 to A11: low, high or open (f, as in floating)
    for pins in messages:
        await b.push(0, sum(1 << i for i, p in enumerate(pins) if p == '1'), sum(1 << i for i, p in enumerate(pins) if p == 'f'))
    await b.clk(int(2 * 204.9 * 60000 / FASTER))
    got = sigrok(b.rec, 'rc_encode', {'data': 8}, ['bits', 'pins', 'code-words'], every=15, slower=FASTER)
    dut._log.info(f'sigrok: {got}')
    assert got == [x for pins in messages for _ in range(4) for x in [y for pair in zip(pins, PINS) for y in pair] + ['Sync']]
    edges = [i for i in range(1, len(b.rec)) if (b.rec[i] ^ b.rec[i - 1]) >> 8 & 1]
    periods = {round((end - start) * FASTER / 6000, 1) for start, end in zip(edges, edges[1:])}
    assert periods == {4, 12, 124}, periods                                 # sigrok only looks at ratios
