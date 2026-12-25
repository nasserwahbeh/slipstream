# SPDX-License-Identifier: Apache-2.0
"""TLC5620, a DAC with four channels from Texas Instruments. The chip plays the controller, at the highest clock rate that the data
sheet allows: 1 MHz (SLAS081E, recommended operating conditions). The host queues channel, gain, value, and when the outputs move.
A model of the DAC, written from the data sheet, checks all its setup, hold and pulse times. Real speed."""
from itertools import pairwise

import cocotb

from bench import *
from judge import sigrok

WIRES = {'clk': 8, 'data': 9, 'load': 10, 'ldac': 11}
ROWS = 'dac-select gain value bit data-latch reg-write voltage-update ldac-fall voltage-update-all invalid-cmd'.split()     # all it has
VREF = 1.5                                                                  # volts: twice that is within the usual full scale of 3.5
MESSAGE = [                                                                 # channel, gain, value, move the outputs?
    (0, 1, 0x00, 0), (1, 2, 0xFF, 0), (2, 1, 0x55, 0), (3, 2, 0xAA, 1),
    (3, 1, 0x01, 0), (1, 1, 0x80, 0), (0, 2, 0x7F, 0), (2, 2, 0xFE, 1),
    (2, 1, 0x25, 1),                                                        # one channel alone, the others stay
]


def dac(record):
    """The DAC as the data sheet describes it. Returns the four outputs after every pulse on LDAC, and all clock periods in ns."""
    at = dict.fromkeys(['data', 'clk fall', 'load fall', 'load rise', 'ldac fall'], -10**6)
    shift, bits, latches, outputs, periods = 0, 0, [(1, 0)] * 4, [], []
    for n, (old, new) in enumerate(pairwise(record)):
        rose = {w for w, pin in WIRES.items() if new & ~old & 1 << pin}
        fell = {w for w, pin in WIRES.items() if old & ~new & 1 << pin}
        since = {edge: (n - then) * 1000 / 60 for edge, then in at.items()}     # ns
        if 'data' in rose | fell:
            assert since['clk fall'] >= 50                                  # tv(DATA-CLK)
            since['data'] = 0
            at['data'] = n
        if 'clk' in fell:
            assert since['data'] >= 50                                      # tsu(DATA-CLK)
            assert since['load rise'] >= 50 and new >> WIRES['load'] & 1    # tsu(LOAD-CLK)
            assert since['clk fall'] >= 1000                                # CLK frequency
            periods.append(since['clk fall'])
            shift = shift << 1 | new >> WIRES['data'] & 1
            bits += 1
            at['clk fall'] = n
        if 'load' in fell:
            assert since['clk fall'] >= 50 and bits == 11                   # tsu(CLK-LOAD)
            latches[shift >> 9 & 3] = (1 + (shift >> 8 & 1), shift & 0xFF)
            bits = 0
            at['load fall'] = n
        if 'load' in rose:
            assert since['load fall'] >= 250                                # tw(LOAD)
            at['load rise'] = n
        if 'ldac' in fell:
            assert new >> WIRES['load'] & 1                                 # tsu(LOAD-LDAC) is 0
            outputs.append(list(latches))
            at['ldac fall'] = n
        if 'ldac' in rose:
            assert since['ldac fall'] >= 250                                # tw(LDAC)
    return outputs, periods


@cocotb.test()
async def tlc5620(dut):
    b = Bench(dut)
    await b.up()
    b.rec = []
    await b.load('\n' + pathlib.Path(H, '..', 'trial', 'tlc5620.s').read_text(encoding='utf8'))
    for channel, gain, value, move in MESSAGE:
        await b.push(0, move << 15 | channel << 9 | (gain - 1) << 8 | value)
    await b.clk(4000)

    registers, outputs, says = {}, [], []
    for channel, gain, value, move in MESSAGE:
        name = 'DAC' + 'ABCD'[channel]
        registers[name] = (gain, value)
        volts = {k: f'{VREF * v / 256 * g:.2f}V' for k, (g, v) in sorted(registers.items())}
        says += [f'DAC select: {name}', f'Gain: x{gain}', f'DAC value: {value}', *f'{channel:02b}{gain - 1}{value:08b}']
        says += ['Falling edge on LOAD', f'Setting {name} register value to {volts[name]}']
        if move:
            outputs.append([registers[k] for k in sorted(registers)])
            says += ['Falling edge on LDAC', 'Updating voltages: ' + ' '.join(f'{k}={v}' for k, v in volts.items())]
    seen, periods = dac(b.rec)
    assert seen == outputs
    assert periods.count(1000) == 10 * len(MESSAGE)                         # within a command always exactly 1 MHz
    assert sigrok(b.rec, 'tlc5620', WIRES, ROWS, {f'vref_{c}': VREF for c in 'abcd'}) == says
