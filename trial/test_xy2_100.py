# SPDX-License-Identifier: Apache-2.0
"""XY2-100, the interface between a laser controller and the mirrors of its scan head. The chip plays the controller of both axes at
2 MHz, which makes 100,000 positions a second (Newson, "rhothor X7 I/O configuration: XY2-100", the data sheet that sigrok links to).
The host sends a path in blocks. It is longer than the chip's buffer and has to run without a gap. The chip makes the parity and
collects the head's status words. The head is a model: it checks the timing in Newson's data sheet, and sends its status as Raylase's
manual "SS-III XY2-100-E Interface" describes it. Real speed."""
import random
from itertools import pairwise

import cocotb

from bench import *
from judge import sigrok

CLK, SYNC, X, Y, STATUS = range(5)
ROWS = ['type', 'command', 'parameter', 'parity', 'position', 'status', 'warning']      # the two others repeat all this bit by bit


class Head:
    """Takes SYNC, X and Y at the falling edge of the clock, and sends the next bit of its status word from there on."""

    def __init__(s, status):
        s.status, s.points = status, []
        s.bits = None                                                       # a frame begins after SYNC was low
        s.old, s.change, s.rises, s.falls = 0xFF, 0, [], []
        s.reply = (0, 0)                                                    # when STATUS changes next, and its new level

    def __call__(s, b):
        edges, s.old = b.pads ^ s.old, b.pads
        if edges & (1 << SYNC | 1 << X | 1 << Y):
            assert not s.falls or b.n - s.falls[-1] >= 6                    # hold time, 100 ns
            s.change = b.n
        if edges & 1 << CLK and b.pads & 1 << CLK:
            s.rises.append(b.n)
        elif edges & 1 << CLK:
            assert b.n - s.change >= 3                                      # setup time, 50 ns
            s.falls.append(b.n)
            s.bit(b.pads >> X & 1, b.pads >> Y & 1, b.pads >> SYNC & 1, b.n + 6)      # answers 100 ns later: line drivers, cable
        if b.n == s.reply[0]:
            b.ext[STATUS] = s.reply[1]

    def bit(s, x, y, sync, later):
        if s.bits is not None:
            word = 0b11 << 18 | s.status[len(s.points)] << 2                # 1 1, sixteen bits, 0 0
            s.reply = (later, word >> 19 - len(s.bits) & 1)
            s.bits.append((x, y))
        if not sync:
            if s.bits:
                words = [int(''.join(map(str, axis)), 2) for axis in zip(*s.bits)]
                assert len(s.bits) == 20
                assert all(w >> 17 == 0b001 and w.bit_count() % 2 == 0 for w in words)
                s.points.append(tuple(w >> 1 & 0xFFFF for w in words))
            s.bits = []


@cocotb.test()
async def xy2_100(dut):
    b, r = Bench(dut), random.Random(1)
    ends = [0, 0xFFFF, 0x8000, 0x7FFF, 1, 0xFFFE, 0x5555, 0xAAAA]
    path = [*zip(ends, reversed(ends))] + [(r.getrandbits(16), r.getrandbits(16)) for _ in range(376)]
    status = [r.getrandbits(16) for _ in range(400)]
    head = Head(status)
    b.dev, b.ext[STATUS], b.rec = [head], 0, []
    await b.up()
    await b.load('\n' + pathlib.Path(H, '..', 'trial', 'xy2_100.s').read_text(encoding='utf8'))
    for i in range(0, len(path), 128):                                      # half of the chip's ring at a time
        half = 2 * i % 512
        while i >= 256 and (await b.rd(1, 1023))[0] // 256 * 256 == half:   # still being sent
            pass
        await b.wr(1, half, [v for point in path[i : i + 128] for v in point])
        await b.push(0, half + 254)
    await b.until(lambda: len(head.points) == len(path) + 2, 200_000, 'the path')
    await b.clk(40)
    record, b.rec = b.rec, None
    await b.wr(2, 0, [0])                                                   # stop, so that the status words stay as they are
    ring = await b.rd(1, 512, 256)

    sent = path + path[-1:] * 2                                             # the last point is repeated until there is a new one
    assert head.points[: len(sent)] == sent
    assert {y - x for x, y in pairwise(head.rises)} == {30}                 # exactly 500 ns, from the first point on without a stop
    assert {y - x for x, y in zip(head.rises, head.falls[1:])} == {15}
    recent = range(len(sent) - 250, len(sent))
    assert [ring[n % 256] for n in recent] == [status[n] for n in recent]
    for axis, wire in enumerate((X, Y)):
        says = []
        for point, word in zip(sent, status):
            says += [f'Status 0x{0b11 << 17 | word << 1:X}', '16 bit Position Frame', 'OK', str(point[axis] - (point[axis] >> 15 << 16))]
        assert sigrok(record, 'xy2-100', {'clk': CLK, 'sync': SYNC, 'data': wire, 'status': STATUS}, ROWS) == says
