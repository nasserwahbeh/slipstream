# SPDX-License-Identifier: Apache-2.0
"""SAE J1850 VPW, 10.4 kbit/s. The chip plays a node that sends. It works out the CRC-8, waits for a free bus, and withdraws and tries
again when a message with priority is sent at the same time. Timing and rules are those in the manual of Motorola's J1850 controller
(S12BDLC Block Guide V01.03, sections 4.1.1 to 4.1.3 and table 4-1): start of frame 200 us, bits of 64 and 128 us, 300 us between
messages. The other node is written from the same text. It sends too, and it reads every message on the bus. Real speed."""
from collections import deque
from itertools import groupby

import cocotb

from bench import *
from judge import sigrok

US = 60                                                                     # clocks
TRIP = 16                                                                   # us through a transceiver and back, typical value


def crc8(data):
    r = 0xFF
    for x in data:
        r ^= x
        for _ in range(8):
            r = (r << 1 ^ (0x1D if r & 0x80 else 0)) & 0xFF
    return r ^ 0xFF


def message(text): return bytes.fromhex(text) + bytes([crc8(bytes.fromhex(text))])
def bits(data): return [x >> i & 1 for x in data for i in range(7, -1, -1)]


def symbols(data):
    """Lengths in us, from the start of frame on. The bus is high, low, high and so on."""
    return [200] + [128 if bit == (i % 2 == 0) else 64 for i, bit in enumerate(bits(data))]


class Node:
    """The other node, and the wire, in steps of a microsecond. The node's own clock runs at the given speed."""
    def __init__(self, speed):
        self.speed = speed
        self.wire = deque([0] * TRIP)
        self.level, self.edge, self.now = 0, 0, 0
        self.bits, self.heard = None, []                                    # bits is None between messages
        self.waiting, self.lost = [], []
        self.drive = 0
        self.sender = self.send()

    def __call__(self, b):
        if b.n % US:
            return
        self.now += 1
        self.wire.append(b.uo >> 2 & 1 | self.drive)
        b.ext[1] = level = self.wire.popleft()
        self.listen(level)
        next(self.sender)

    def listen(self, level):
        t = self.now - self.edge
        if level == self.level:
            if self.bits and not level and t > 239:                         # end of frame
                data = bytes(int(''.join(map(str, self.bits[i:i + 8])), 2) for i in range(0, len(self.bits), 8))
                assert len(self.bits) % 8 == 0 and crc8(data) == 0xFF ^ 0xC4
                self.heard.append(data)
                self.bits = None
            return
        if self.bits is not None:
            assert 34 < t <= 163, f'symbol of {t} us'
            self.bits.append(int((t <= 96) == self.level))
        elif level:
            assert self.drive or t >= 298, f'the chip began after {t} us'
        else:
            assert 163 < t <= 239, f'start of frame of {t} us'
            self.bits = []
        self.level, self.edge = level, self.now

    def beaten(self, mine):
        """True as soon as a one of its own is a zero on the bus."""
        seen = self.bits or []
        if self.bits is not None and self.level and self.now - self.edge > 96:
            seen = seen + [0]
        for own, bus in zip(mine, seen):
            if own != bus:
                assert own == 1, 'a zero of this node was not a zero on the bus'
                return True
        return False

    def send(self):
        while True:
            yield
            if not self.waiting or self.level or self.now - self.edge < 240:
                continue
            while not self.level and self.now - self.edge < 300 / self.speed - TRIP:
                yield
            data, end, won = self.waiting[0], self.now, True
            for i, length in enumerate(symbols(data)):
                self.drive = 1 - i % 2
                end += length / self.speed
                while won and self.now < end:
                    yield
                    won = not self.beaten(bits(data))
            self.drive = 0
            if won:
                self.waiting.pop(0)
            else:
                self.lost.append(data)


def text(data):
    """What sigrok prints: four header bytes, data if there is any, checksum."""
    more = [data[4:-1].hex(' ')] if len(data) > 5 else []
    return ['1x SOF', *(f'{x:02x}' for x in data[:4]), *more, f'{data[-1]:02x}', 'EOF']


@cocotb.test()
async def sae_j1850_vpw(dut):
    one = b'123456789\x4b'                                                  # 4b is the published check value of this CRC
    two = message('68 6a f1 09 02')                                         # asks a car for its identification number
    urgent, answer = message('08 ff 10 03'), message('38 6b 10 44')
    b, node = Bench(dut), Node(1.02)
    b.dev = [node]
    await b.up()
    await b.load('\n' + pathlib.Path(H, '..', 'trial', 'sae_j1850_vpw.s').read_text(encoding='utf8'))
    b.rec = []
    await b.push(0, len(one) - 1, *one[:-1])
    await b.until(lambda: b.uo >> 2 & 1, 400 * US, 'start of frame')
    await b.clk(5 * US)
    node.waiting = [urgent, answer]                                         # begins before the chip's edge has reached it
    await b.push(0, len(two) - 1, *two[:-1])
    assert await b.pop(2, 4000) == [2, 2]                                   # both needed a second attempt
    await b.clk(400 * US)
    # The chip gives way to the urgent message, wins against the answer, gives way to it the next time, and sends again.
    assert node.heard == [urgent, one, answer, two]
    assert node.lost == [answer]
    # The classes 'bit' and 'byte' only repeat the others.
    rows = ['sof', 'ifs', 'prio', 'dest', 'src', 'mode', 'data', 'csum', 'm1_pid', 'warn']
    assert sigrok(b.rec, 'sae_j1850_vpw', {'data': 1}, rows, every=60) == [x for m in node.heard for x in text(m)]
    # The chip's own pin: whole messages are exact to the clock, and when it is beaten nothing follows the lost bit.
    runs = [(level, len(list(g))) for level, g in groupby(x >> 8 & 1 for x in b.rec)]
    tries = [[n for _, n in g] for idle, g in groupby(runs, lambda x: x[0] == 0 and x[1] > 200 * US) if not idle]
    clocks = lambda m: [us * US for us in symbols(m)]
    assert tries == [clocks(one)[:3], clocks(one), clocks(two)[:3], clocks(two)]
