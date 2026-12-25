# SPDX-License-Identifier: Apache-2.0
"""Sony's infrared remote control code (SIRC). The chip plays the remote control and drives the LED with the 40 kHz carrier (uo2).

sigrok's decoder wants the signal without the carrier, as a receiver module gives it. So the test models that module as the other side:
its output, on pad uio0, is low while the carrier comes in, and is what sigrok reads.

Timing from https://www.sbprojects.net/knowledge/ir/sirc.php, the page that the decoder names: a start burst of 2.4 ms, 1.2 ms for a 1,
0.6 ms for a 0, 0.6 ms between bursts, lowest bit first, a new frame every 45 ms while the key is held, and a carrier that is on for a
quarter to a third of its period. sigrok accepts bursts that are 30% off. The model is stricter: it checks the carrier, and the length of
every burst and space to within a tenth of 0.6 ms."""
import cocotb

from bench import *
from judge import sigrok

SOURCE = '\n' + pathlib.Path(H, '..', 'trial', 'ir_sirc.s').read_text()


class Receiver:
    def __init__(self, faster):
        self.period = 60e6 / 40000 / faster
        self.led, self.rise, self.out, self.changes = 0, -1e9, 1, []

    def __call__(self, b):
        led = b.uo >> 2 & 1
        if led and not self.led:
            assert self.out or abs(b.n - self.rise - self.period) <= 1, 'carrier frequency'
            self.rise = b.n
        if self.led and not led:
            assert self.period / 4 <= b.n - self.rise <= self.period / 3, 'carrier duty cycle'
        self.led = led
        out = int(b.n - self.rise > 1.5 * self.period)
        if out != self.out:
            self.changes.append(b.n)
        self.out = b.ext[0] = out

    def units(self):
        """The lengths of all bursts and spaces so far, in units of 0.6 ms, which is 24 periods of the carrier."""
        lengths = [(end - start) / (24 * self.period) for start, end in zip(self.changes, self.changes[1:])]
        assert all(abs(length - round(length)) < 0.1 for length in lengths), lengths
        return [round(length) for length in lengths]


async def press(dut, keys, ms, faster=1):
    b = Bench(dut)
    b.ext[0] = 1
    await b.up()
    await b.load(SOURCE, T=500 // faster)
    b.dev = [receiver := Receiver(faster)]
    b.rec = []
    said, units = [], []
    for address, command, extended, length, frames, name in keys:
        await b.push(0, address << 8 | command, frames << 13 | length << 8 | (extended or 0))
        bits = [(command | address << 7 | (extended or 0) << 12) >> i & 1 for i in range(length)]
        fields = [f'Command: 0x{command:02X}', f'Address: 0x{address:02X}'] + ([] if extended is None else [f'Extended: 0x{extended:02X}'])
        said += (['AGC', 'Pause', 'Start'] + [str(bit) for bit in bits] + fields + [name]) * frames
        frame = [4, 1] + [unit for bit in bits for unit in (1 + bit, 1)]
        frame[-1] = 75 - sum(frame[:-1])                                    # silence until 45 ms after the start
        units += frame * frames
    await b.clk(int(ms * 60000 / faster))
    got = sigrok(b.rec, 'ir_sirc', {'ir': 0}, ['bits', 'fields', 'remotes', 'warnings'], every=60 // faster, slower=faster)
    dut._log.info(f'sigrok: {got}')
    assert got == said
    assert receiver.units() == units[:-1]                                   # the last silence has not ended


@cocotb.test()
async def ir_sirc(dut):
    """The power key of a television: 12 bits, 20 ms, at real speed."""
    await press(dut, [(0x01, 0x15, None, 12, 1, 'TV: Power')], 20.5)


@cocotb.test()
async def ir_sirc_long_codes(dut):
    """Volume up on an amplifier, 15 bits, held for two frames, then play on a Blu-ray player, 20 bits. 127 ms, run ten times faster."""
    await press(dut, [(0x30, 0x12, None, 15, 2, 'Keypad: Volume Up'), (0x1A, 0x1A, 0xE2, 20, 1, 'BlueRay: Play')], 128, faster=10)
