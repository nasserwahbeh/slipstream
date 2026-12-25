# SPDX-License-Identifier: Apache-2.0
"""Talks to the FPGA board over one USB serial port: gives sw/board/slipstream.py its xfer(), and reads the board's registers.
Needs pyserial. A simulation can pass its own io(bytes to send, length of the reply) instead of a port name."""
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'sw'), str(ROOT / 'sw' / 'board')]
from slipstream import Slipstream  # noqa: E402
from ssasm import assemble  # noqa: E402

CONTROL, ID, STATUS, DELAY, SECONDS = 0, 1, 2, 3, 4
COUNTERS = {'sent': 8, 'ok_good': 9, 'ok_bad': 10, 'forged': 11, 'lost': 12, 'wrong': 13, 'missing': 14}
RUN, UI3_JUDGE, UI3_UO5, LISTEN_INSIDE, BYPASS, DAMAGE, OTHER = (1 << i for i in range(7))
OWN_DELAY = 2                              # what the judge reads when it listens to itself


class Board:
    def __init__(self, port, io=None):
        self.io = io or self._open(port)
        self.chip = Slipstream(self.xfer)

    def _open(self, port):
        import serial
        line = serial.Serial(port, 115200, timeout=2)
        time.sleep(.1)
        line.reset_input_buffer()

        def io(data, n):
            line.write(data)
            reply = line.read(n)
            if len(reply) != n:
                time.sleep(.2)
                line.reset_input_buffer()
                raise OSError(f'the board sent {len(reply)} of {n} bytes: check the port, the cable and that the bitstream is loaded')
            return reply
        return io

    def xfer(self, data):
        if not 1 <= len(data) <= 256:
            raise ValueError('1 to 256 bytes per transfer')
        return self.io(bytes([0xA5, len(data) & 255]) + data, len(data))

    def write(self, register, value):
        if self.io(bytes([0xB0, register]) + value.to_bytes(4, 'big'), 1) != b'\x06':
            raise OSError('board register write not confirmed')

    def read(self, register):
        return int.from_bytes(self.io(bytes([0xB1, register]), 4), 'big')

    def open(self):
        if self.read(ID) != 0x53534631:
            raise OSError('this is not the Slipstream bitstream')
        self.write(STATUS, 1)              # reset the chip

    def load(self, source, lane_owner=0, **equ):
        """Assemble a program and start it. source is a path or the text of a program."""
        text = source.read_text(encoding='utf8') if isinstance(source, pathlib.Path) else source
        program = assemble(text, equ)
        self.chip.load(program.words, program.entry, lane_owner=lane_owner)

    def judge(self, flags, lenmask=255, gap=96):
        self.write(CONTROL, gap << 16 | lenmask << 8 | flags)

    def counts(self):
        return {name: self.read(register) for name, register in COUNTERS.items()}

    def delay(self):
        """Smallest and largest delay through the chip in clocks."""
        d = self.read(DELAY)
        return (d & 255) - OWN_DELAY, (d >> 8 & 255) - OWN_DELAY
