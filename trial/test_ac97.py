# SPDX-License-Identifier: Apache-2.0
"""AC'97: the chip is the controller, the side of the link that resets the codec and starts every frame. The codec makes the bit clock,
12.288 MHz, the only speed there is: 256 bits per frame, 48,000 frames a second (Intel's specification, revision 2.2, section 4.2).
The host puts registers and samples into data memory. The chip resets the codec and waits until it reports ready. It makes SYNC, the tags
and the slots, and gives the host what the codec answers. The message: three registers written, three read and ten stereo samples, two of
them in one frame with a register.

The codec is a model written from the specification, with a clock of its own. It checks every time that the specification sets for SYNC,
SDATA_OUT and the reset: set-up and hold time at the falling edge of the clock (table 49), 15 ns at most after the rising edge (table 48),
the cold reset (tables 45 and 53), SYNC high for 16 of every 256 bits. Its own data comes as late as table 48 allows. Real speed.
sigrok's two rows of single bits are left out, because they repeat the numbers."""
import random
from itertools import pairwise

import cocotb

from bench import *
from judge import sigrok

SYNC, CLK, SDO, SDI, RST = range(5)
SETUP, HOLD, DELAY = 10, 10, 15                         # ns
RESET, STARTUP = 1000, 162.8                            # ns: the shortest reset, and from its end to the first clock edge
ENDS = [0, *range(16, 257, 20)]                         # where the tag and the twelve slots begin and end
MASTER, PCM_OUT, VENDOR = 0x02, 0x18, 0x7C              # registers


class Codec:
    """Takes SYNC and SDATA_OUT when its clock falls and changes SDATA_IN after it has risen. It is ready after a few frames."""

    def __init__(self, error, high, wait, busy):
        self.period, self.high = 1e9 / 12.288e6 * (1 + error * 1e-6), high
        self.wait, self.busy = wait, busy
        self.pads = 0xFF
        self.changed = {}                               # when a pin of the chip last changed, in ns
        self.start = None                               # first rising edge of the clock
        self.fall, self.falls = None, 0                 # the last falling edge, and how many there were
        self.setup, self.hold, self.delay = 1000, 1000, 0           # the worst seen so far
        self.sync, self.bits, self.output = 1, None, {}
        self.frames, self.registers, self.answer = [], {VENDOR: 0x8384}, None

    def __call__(self, b):
        now = (b.n - 0.5) * TCK                         # the edge of the chip's clock that made these levels
        moved, self.pads = b.pads ^ self.pads, b.pads
        for pin in (SYNC, SDO, RST):
            if moved >> pin & 1:
                self.changed[pin] = now
        if moved >> RST & 1:
            self.reset(b, now, b.pads >> RST & 1)
        if self.start is None:
            return
        if self.fall and moved & (1 << SYNC | 1 << SDO):
            self.hold = min(self.hold, now - self.fall)
            self.delay = max(self.delay, now - self.fall - (self.period - self.high))
        fall = self.start + self.falls * self.period + self.high
        if fall < now + TCK:
            self.setup = min(self.setup, fall - max(self.changed[SYNC], self.changed[SDO]))
            self.fall, self.falls = fall, self.falls + 1
            self.take(b.pads >> SYNC & 1, b.pads >> SDO & 1)
        seen = now + 2 * TCK - self.start               # the chip will look at what is set here at this time
        b.ext[CLK] = int(seen > 0 and seen % self.period < self.high)
        b.ext[SDI] = self.output.get((seen - DELAY) // self.period, 0)

    def reset(self, b, now, level):
        if level:
            assert now - self.low >= RESET, 'reset'
            assert not b.pads & (1 << SYNC | 1 << SDO), 'test mode'
            assert now - max(self.changed[SYNC], self.changed[SDO]) >= 15, 'test mode'
            self.start = now + self.wait
        else:
            self.low, self.start = now, None
            b.ext[CLK] = b.ext[SDI] = None              # not driven during the reset

    def take(self, sync, bit):
        if self.bits is not None:
            self.bits.append(bit)
            assert sync == (len(self.bits) < 16 or len(self.bits) == 256), 'SYNC'
        if sync and not self.sync:
            if self.bits:
                self.frame([number(self.bits[i:j]) for i, j in pairwise(ENDS)])
            for i, value in enumerate(to_bits(self.speak())):
                self.output[self.falls + i] = value
            self.bits = []
        self.sync = sync

    def frame(self, slots):
        self.frames.append(slots)
        self.answer = None
        if slots[0] & 0x4000:
            register, value = slots[1] >> 12 & 0x7F, slots[2] >> 4
            if slots[1] >> 19:
                self.answer = register, self.registers[register]
            else:
                assert slots[0] & 0x2000, 'write without data'
                self.registers[register] = value

    def speak(self):
        """The next frame to the chip."""
        return heard(len(self.frames) >= self.busy, self.answer)


def number(bits):
    return int(''.join(map(str, bits)), 2)


def to_bits(slots):
    return [int(c) for slot, (i, j) in zip(slots, pairwise(ENDS)) for c in f'{slot:0{j - i}b}']


def heard(ready, answer):
    """The slots of a frame from the codec."""
    register, value = answer or (0, 0)
    return [ready << 15 | (0x6000 if answer else 0), register << 12, value << 4] + [0] * 10


def told(access=None, samples=None):
    """The slots of a frame to the codec, and what the host puts into data memory for it."""
    read, register, value = access or (0, 0, 0)
    left, right = samples or (0, 0)
    tag = 0x8000 | (access is not None) << 14 | (access is not None and not read) << 13 | (samples is not None) * 0x1800
    memory = [read << 15 | register << 8 | (samples is not None) << 1 | (access is not None), value, left, right]
    return [tag, read << 19 | register << 12, value << 4, left << 4, right << 4] + [0] * 8, memory


def reading(out, into):
    """What sigrok has to say about one frame."""
    text = []
    for i, (o, n) in enumerate(zip(out, into)):
        digits = 5 if i else 4
        text += [f'{o:0{digits}x}', f'{n:0{digits}x}']
        for side, tag, slot in (('out', out[0], o), ('in', into[0], n)):
            if i == 0:
                text += ['READY: 1' if slot >> 15 else 'ready: 0', f'VALID: {slot >> 3 & 0xFFF:3x}', f'CODEC: {slot & 3:x}']
            elif not tag >> 15 - i & 1:
                pass
            elif i == 1 and side == 'out':
                text += ['READ' if slot >> 19 else 'WRITE', f'ADDR: {slot >> 12 & 0x7F:2x}']
            elif i == 1:
                text += [f'ADDR: {slot >> 12:2x}', f'REQ: {slot >> 2 & 0x3FF:3x}']
            elif i == 2:
                text += [f'DATA: {slot >> 4:4x}']
            else:
                text += [f'{slot:05x}']
    return text


@cocotb.test()
async def ac97(dut):
    """Three codecs. Their clocks are exact, 0.03% slow and 0.03% fast, and high for 40.7, 36 and 45 ns, the limits in table 47."""
    b, r = Bench(dut), random.Random(1)
    await b.up()
    for error, high, busy in ((0, 40.7, 1), (300, 36, 3), (-300, 45, 2)):
        b.dev, b.ext = [], {}
        dut.rst_n.value = 0
        await b.clk(3)
        dut.rst_n.value = 1
        await b.clk(5)
        volume, level = r.getrandbits(16), r.getrandbits(16)
        sound = [(0x8000, 0x7FFF), (0x0001, 0xFFFE), *((r.getrandbits(16), r.getrandbits(16)) for _ in range(6))]
        setting = [told((0, MASTER, volume)), told((0, PCM_OUT, level)), told((1, MASTER, 0)), told((1, VENDOR, 0))]
        playing = [told(samples=x) for x in sound] + [told((0, MASTER, level), sound[0]), told((1, MASTER, 0), sound[1])]
        message = setting + playing
        codec = Codec(error, high, r.uniform(STARTUP, 3000), busy)
        b.dev, b.rec = [codec], []
        await b.wr(1, 0, [word for _, memory in message for word in memory])
        await b.load('\n' + pathlib.Path(H, '..', 'trial', 'ac97.s').read_text(encoding='utf8'))
        await b.wr(3, 3, [len(setting) << 10, len(playing) << 10 | 4 * len(setting)])

        idle = busy + 2                                 # ready comes in frame number busy, when the one after it is already built
        total = idle + len(message) + 2
        await b.until(lambda: len(codec.frames) == total and len(codec.bits) == 8, 2000 * total, 'the frames')
        record, b.rec = b.rec, None
        dut._log.info(f'set-up time {codec.setup:.1f} ns, hold time {codec.hold:.1f} ns, output delay {codec.delay:.1f} ns')
        assert codec.setup >= SETUP and codec.hold >= HOLD and codec.delay <= DELAY
        assert await b.pop(6) == [MASTER, volume, VENDOR, 0x8384, MASTER, level]
        assert not b.fight

        out = [[0] * 13] * idle + [slots for slots, _ in message] + [[0] * 13] * 2
        into = [heard(i >= busy, None) for i in range(total)]
        for i, answer in ((2, (MASTER, volume)), (3, (VENDOR, 0x8384)), (len(message) - 1, (MASTER, level))):
            into[idle + i + 1] = heard(1, answer)       # one frame after the question
        assert codec.frames[:total] == out
        got = sigrok(record, 'ac97', {'sync': SYNC, 'clk': CLK, 'out': SDO, 'in': SDI},
                     ['slots-out-raw', 'slots-out', 'slots-in-raw', 'slots-in', 'warnings', 'errors'])
        assert got == [text for frame in zip(out, into) for text in reading(*frame)]
