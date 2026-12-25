# SPDX-License-Identifier: Apache-2.0
"""Slipstream driver. Runs on the demo board's RP2350 (MicroPython) and on a PC for testing: it only needs an object with
xfer(bytes) -> bytes that does one SPI mode 0 transfer with chip select low. Programs are loaded from the .hex files that
sw/ssasm.py writes, so the assembler is not needed on the board."""

ID = 0x5353
# sw/board/clean.s, assembled. Thread 0 starts at 0, the others at 16.
CLEAN = (0xD742000A, 0xD4020000, 0xDB42000A, 0xD8020000, 0xD742000A, 0xD4020000, 0xDB42000A, 0xD8020000,
         0xD1020000, 0x0038F000, 0x00B9F000, 0x013AF000, 0x01BBF000, 0x020C9000, 0x028D9000, 0x030E9000,
         0x30020000, 0x32020000, 0x34020000, 0x36020000, 0x38020000, 0x3A020000, 0x3C020000, 0x3E020000,
         0x4800001A, 0xF1000000, 0xA0000000, 0x40000018)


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

    def check(self, words=1024):
        """Is the chip there, and do both memories hold data? Returns a list of problems, empty if all is well.
        Stops every thread and overwrites the first words of both memories: all 1024 if not told otherwise."""
        bad = []
        if self.read(2, 3)[0] != ID:
            return ['wrong ID: check the SPI wiring, the clock and reset']
        self.run(0)
        for space, name in ((0, 'program'), (1, 'data')):
            for seed in (0x5A5A, 0xA5A5):
                for a in range(0, words, 64):
                    self.write(space, a, [(a + i) * 0x9E37 & 0xFFFF ^ seed for i in range(64)])
                for a in range(0, words, 64):
                    if self.read(space, a, 64) != [(a + i) * 0x9E37 & 0xFFFF ^ seed for i in range(64)]:
                        bad.append('%s memory fails near %d' % (name, a))
        return bad

    def run(self, mask):
        self.write(2, 0, [mask])

    def clean(self, tries=1000):
        """Undo what a previous program left behind: running lanes, open-drain pins, driven pins, queued words, r0-r7."""
        self._start(CLEAN, {0: 0, 1: 16, 2: 16, 3: 16}, (0x3FFF,) * 4, 0)
        for _ in range(tries):
            if self.read(2, 1)[0] & 15 == 15:
                break
        else:
            raise OSError('the clean-up program does not end: check the SPI wiring and the clock')
        for _ in range(8):                  # what the host queue can hold
            if not self.read(3, 0, 2)[0] >> 15:
                break
        self.write(2, 1, [0x7010])          # clear the interrupt, the refused flag and the alarms

    def load(self, words, entries, pins=(0x3FFF,) * 4, lane_owner=0):
        """words: 32-bit program words. entries: {thread: start address}. Stops everything, then starts the threads in entries."""
        self.clean()
        self._start(words, entries, pins, lane_owner)

    def _start(self, words, entries, pins, lane_owner):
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

    def alarms(self):
        """The lanes that broke the promise of docs/SPEC.md section 6 since the last call: a frame they passed on was cut short,
        left with a correction unpaid, or was changed where nobody asked. No program can hide this."""
        a = self.read(2, 1)[0] >> 13 & 3
        if a:
            self.write(2, 1, [a << 13])
        return [lane for lane in (0, 1) if a >> lane & 1]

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
