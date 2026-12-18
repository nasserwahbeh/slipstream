# SPDX-License-Identifier: Apache-2.0
"""Slipstream driver. Runs on the demo board's RP2350 (MicroPython) and on a PC for testing: it only needs an object with
xfer(bytes) -> bytes that does one SPI mode 0 transfer with chip select low. Programs are loaded from the .hex files that
sw/ssasm.py writes, so the assembler is not needed on the board."""

ID = 0x5353


class Slipstream:
    def __init__(self, xfer):
        self.x = xfer

    def write(self, space, addr, words):
        w = 0x8000 | space << 12 | addr
        b = bytearray([w >> 8, w & 255])
        for v in words:
            b.append(v >> 8 & 255)
            b.append(v & 255)
        self.x(bytes(b))

    def read(self, space, addr, n=1):
        w = space << 12 | addr
        r = self.x(bytes([w >> 8, w & 255, 0]) + bytes(2 * n))[3:]
        return [r[2 * i] << 8 | r[2 * i + 1] for i in range(n)]

    def check(self):
        """Is the chip there, and do both memories hold data? Returns a list of problems, empty if all is well.
        Stops every thread and overwrites both memories."""
        bad = []
        if self.read(2, 3)[0] != ID:
            return ['wrong ID: check the SPI wiring, the clock and reset']
        self.run(0)
        for space, size, name in ((0, 1024, 'program'), (1, 1024, 'data')):
            for seed in (0x5A5A, 0xA5A5):
                for a in range(0, size, 64):
                    self.write(space, a, [(a + i) * 0x9E37 & 0xFFFF ^ seed for i in range(64)])
                for a in range(0, size, 64):
                    if self.read(space, a, 64) != [(a + i) * 0x9E37 & 0xFFFF ^ seed for i in range(64)]:
                        bad.append('%s memory fails near %d' % (name, a))
        return bad

    def run(self, mask):
        self.write(2, 0, [mask])

    def load(self, words, entries, pins=(0x3FFF,) * 4, lane_owner=0):
        """words: 32-bit program words. entries: {thread: start address}. Starts the threads in entries."""
        self.run(0)
        for a in range(0, len(words), 32):
            h = []
            for w in words[a:a + 32]:
                h += [w & 0xFFFF, w >> 16]
            self.write(0, 2 * a, h)
        self.write(2, 4, [entries.get(t, 0) for t in range(4)])
        self.write(2, 8, list(pins))
        self.write(2, 12, [lane_owner])
        m = 0
        for t in entries:
            m |= 1 << t
        self.run(m)

    def push(self, thread, value, tries=10000):
        for _ in range(tries):
            if not self.read(2, 2)[0] >> thread & 1:
                self.write(3, thread, [value])
                return
        raise OSError('queue %d stays full: is the thread running?' % thread)

    def pop(self, tries=10000):
        """Next (thread, value) from the host queue."""
        for _ in range(tries):
            h, d = self.read(3, 0, 2)
            if h >> 15:
                return h >> 12 & 3, d
        raise OSError('nothing arrived')


def read_hex(path):
    with open(path) as f:
        return [int(x, 16) for x in f.read().split()]
