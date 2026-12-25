# SPDX-License-Identifier: Apache-2.0
"""PWM. The chip plays the controller of a 4-wire computer fan: 25 kHz, open drain (Intel, 4-Wire Pulse Width Modulation (PWM)
Controlled Fans, revision 1.3: "target frequency 25 kHz"). The host changes the duty cycle while the output runs, at random moments of
the period. Real speed."""
import random
from itertools import groupby

import cocotb

from bench import *
from judge import sigrok

P = 2400                                                                    # clocks per period
HIGH = [720, 1800, 8, 2392, 1001, 1002, 1199, 600, 240]                     # 8 and 2392 are the shortest and the longest pulse


@cocotb.test()
async def pwm(dut):
    b, r = Bench(dut), random.Random(1)
    await b.up()
    await b.load('\n' + pathlib.Path(H, '..', 'trial', 'pwm.s').read_text(encoding='utf8'))
    driven = set()
    b.dev.append(lambda b: driven.add((I(dut.uio_oe.value) & 1, I(dut.uio_out.value) & 1)))
    await b.push(0, HIGH[0])
    await b.clk(2 * P)
    b.rec = []
    for high in HIGH[1:]:
        await b.clk(r.randrange(2 * P, 4 * P))
        await b.push(0, high)
    await b.clk(4 * P)
    got = sigrok(b.rec, 'pwm', {'data': 0}, ['duty-cycle', 'period', 'frequency'])
    periods = [tuple(got[i : i + 3]) for i in range(0, len(got), 3)]
    # Equal neighbours count once. A period that is cut, stretched or mixed from two values would show up as one more.
    assert [p for p, _ in groupby(periods)] == [(f'{100 * high / P:f}%', '40.0 μs', '25.000 kHz') for high in HIGH]
    assert len(periods) > 3 * len(HIGH)
    for high, level in ((0, 0), (P, 1)):                                    # no edges, so nothing for sigrok to read
        await b.push(0, high)
        await b.clk(2 * P)
        b.rec = []
        await b.clk(4 * P)
        assert {x & 1 for x in b.rec} == {level}
    assert (1, 0) in driven and (1, 1) not in driven                        # open drain: the pin pulls low or lets go
