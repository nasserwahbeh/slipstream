# SPDX-License-Identifier: Apache-2.0
"""Step and direction. The chip plays the controller of a stepper motor. The host sends only how many steps to go; the chip works out
the time of every step for an even rise and fall of the speed. The numbers are those of a 3D printer's extruder in the default
settings of the Marlin firmware: 500 steps/mm, 25 mm/s and 3000 mm/s2, which is 12500 steps/s and 1500000 steps/s2. The motor driver
here checks the limits from the data sheet of the DRV8825. Real speed."""
from itertools import pairwise
from math import isqrt

import cocotb

from bench import *
from judge import CLOCK, sigrok

ACC, TOP = 1_500_000, 12_500
STEP, DIR = 8, 9                                                            # bits in the record


def due(m): return 16 * isqrt(2 * m * CLOCK ** 2 // (ACC * 16 ** 2))        # clocks from rest to step m, rounded down to 16


def steps(moves):
    """Time and direction of every step. Each move begins and ends at rest, and the top speed limits its middle."""
    now, out = 0, []
    for x in moves:
        for k in range(abs(x)):
            m = min(k, abs(x) - k)                                          # steps to the nearer end
            now += max(due(m + 1) - due(m), CLOCK // TOP)
            out.append((now, 1 if x > 0 else -1))
        now += due(1)
    return out


def driver(record):
    """Position of the motor. STEP must stay high and low for 1.9 us, and DIR must not change within 650 ns of a rising STEP."""
    position, edge, rise, turn, old = 0, -1000, -1000, -1000, record[0]
    for t, new in enumerate(record):
        changed = old ^ new
        if changed >> DIR & 1:
            assert t - rise >= 39
            turn = t
        if changed >> STEP & 1:
            assert t - edge >= 114
            edge = t
            if new >> STEP & 1:
                assert t - turn >= 39
                rise = t
                position += 1 if new >> DIR & 1 else -1
        old = new
    return position


@cocotb.test()
async def stepper_motor(dut):
    moves = [120, -30]                                                      # the second one is too short to reach top speed
    b = Bench(dut)
    await b.up()
    await b.load('\n' + pathlib.Path(H, '..', 'trial', 'stepper_motor.s').read_text(encoding='utf8'))
    b.rec = []
    await b.push(0, *(x & 0xFFFF for x in moves))
    assert await b.pop(2, 6000) == [abs(x) for x in moves]
    await b.clk(100)
    assert driver(b.rec) == sum(moves)
    # sigrok prints, from the second step on, the speed since the step before and the position between the two.
    expect, position = [], 0
    for (t0, way), (t1, _) in pairwise(steps(moves)):
        position += way
        expect += [f'{CLOCK / (t1 - t0):.0f} steps/s', f'{position} steps']
    assert sigrok(b.rec, 'stepper_motor', {'step': STEP, 'dir': DIR}, ['speed', 'position'], every=16) == expect
