# SPDX-License-Identifier: Apache-2.0
"""SD card on the SD bus, clock and command line: the chip is the host. It takes two cards through identification at 400 kHz, the highest
rate that the SD Physical Layer Simplified Specification allows there (version 3.01, sections 4.2 and 4.4): CMD0, CMD8, CMD55 and ACMD41
until the card is ready, CMD2, CMD3. Then it reads the CSD register and the status with CMD9 and CMD13 at 2.5 MHz, where 0 to 25 MHz are
allowed. The host queues the command, its argument, the kind of answer and the clock rate. All else on the wire is the chip's work, both
CRC7 included.

The other side is a card written from chapter 4 of the specification. It checks set-up and hold time, the clock rate, the 74 clocks before
the first command and the 8 after each one, the fixed bits and the CRC7. It stays silent if a command is not allowed in its state.

sigrok's decoder has no warnings and prints the CRC7 without checking it. Its row of decoded bits is left out: it holds the names of the
register bits, always the same, without their values, which are in the row of raw bits. It ignores the data lines, so they are not used."""
import random

import cocotb

from bench import *
from judge import sigrok

SLOW, FAST = 75, 12                                     # half a period of the card's clock, in clocks of the chip: 400 kHz, 2.5 MHz
NONE, R1, R2, R3 = range(4)                             # kinds of answer as the program counts them. R6 and R7 have the shape of R1
WORDS = [0, 4, 10, 3]                                   # what the host gets for each
IDLE, READY, IDENT, STANDBY = range(4)                  # states of a card, as it reports them


def to_bits(value, n):
    return [value >> n - 1 - i & 1 for i in range(n)]


def number(bits):
    return int(''.join(map(str, bits)), 2)


def crc7(bits):
    value = 0
    for b in bits:
        feedback = value >> 6 ^ b
        value = (value << 1 ^ (0b0001001 if feedback else 0)) & 0x7F
    return value


def token(host, index, argument):
    """48 bits: a command, or an answer of the same shape."""
    body = [0, host] + to_bits(index, 6) + to_bits(argument, 32)
    return body + to_bits(crc7(body), 7) + [1]


# the examples in section 4.5 of the specification
assert [crc7(token(*x)[:40]) for x in ((1, 0, 0), (1, 17, 0), (0, 17, 0x900))] == [0b1001010, 0b0101010, 0b0110011]


class Card:
    """Reads CMD at the rising edge of the clock and changes it after the falling edge. The simplified specification leaves out the numbers
    for that. They are here as card makers print them: set-up and hold time 5 ns; output delay up to 50 ns during identification, up to
    14 ns later (Integral S-18244, section 5.2.1); an answer starts after 2 to 64 clocks, after exactly 5 for CMD2 and ACMD41 (SanDisk SD
    Card Product Manual 2.2, section 4.13)."""

    def __init__(self, r, large, busy):
        self.address = r.randrange(1, 1 << 16)
        self.identity, self.properties = r.getrandbits(120), r.getrandbits(120)     # the registers CID and CSD
        self.large, self.busy = large, busy             # more than 2 GB; how often it is not ready yet
        self.waits = iter([2, 64] + [r.randint(2, 64) for _ in range(20)])
        self.state, self.application, self.fast = IDLE, False, False
        self.clk, self.cmd = 0, 1
        self.rise = self.fall = self.change = -1000     # when, in clocks of the chip
        self.clocks = 0                                 # of the bus
        self.heard, self.output = [], []
        self.tokens = []                                # all that was on the line: number of the first clock, bits
        self.damage = None                              # a bit to turn over in every answer

    def __call__(self, b):
        clk, cmd = b.uo >> 2 & 1, b.pads & 1
        if cmd != self.cmd:
            assert (b.n - self.rise) * TCK >= 5, 'hold time'
            self.change = b.n
        if clk > self.clk:
            assert (b.n - self.change) * TCK >= 5, 'set-up time'
            assert 60e6 / (b.n - self.rise) <= (25e6 if self.fast else 400e3), 'clock rate'
            self.rise = b.n
            if not self.output:
                self.listen(cmd)
            self.clocks += 1
        if clk < self.clk:
            self.fall = b.n
        if self.output and b.n == self.fall + (0 if self.fast else 2):      # 8 or 42 ns after the edge at the pad
            b.ext[0] = self.output.pop(0)
        self.clk, self.cmd = clk, cmd

    def listen(self, bit):
        if not self.heard:
            if bit:
                return
            if self.tokens:
                first, bits = self.tokens[-1]
                assert self.clocks - (first + len(bits)) >= 8, 'clocks after a token'
            else:
                assert self.clocks >= 74, 'clocks before the first command'
            self.fast = self.state == STANDBY
        self.heard.append(bit)
        if len(self.heard) < 48:
            return
        command, self.heard = self.heard, []
        index, argument = number(command[2:8]), number(command[8:40])
        assert command == token(1, index, argument), 'fixed bits and CRC7'
        self.tokens.append((self.clocks - 47, command))
        answer = self.answer(index, argument)
        if answer:
            if self.damage is not None:
                answer[self.damage] ^= 1
            wait = 5 if index in (2, 41) else next(self.waits)
            self.tokens.append((self.clocks + wait + 1, answer))
            self.output = [None] * wait + answer + [None]

    def answer(self, index, argument):
        application, self.application = self.application, False
        called = argument >> 16 == (self.address if self.state == STANDBY else 0)
        status = self.state << 9 | 1 << 8
        if index == 0:
            self.state = IDLE
        elif index == 8 and self.state == IDLE and argument >> 8 == 1:      # 2.7 to 3.6 V
            return token(0, 8, argument)
        elif index == 55 and called:
            self.application = True
            return token(0, 55, status | 1 << 5)
        elif index == 41 and application and self.state == IDLE:
            ready = self.busy == 0 and (argument >> 30 & 1 or not self.large)
            self.busy = max(0, self.busy - 1)
            self.state = READY if ready else IDLE
            return [0, 0] + [1] * 6 + [int(ready), int(ready and self.large)] + to_bits(0xFF8000, 30) + [1] * 8
        elif index == 2 and self.state == READY:
            self.state = IDENT
            return self.register(self.identity)
        elif index == 3 and self.state == IDENT:
            self.state = STANDBY
            return token(0, 3, self.address << 16 | status)
        elif index == 9 and self.state == STANDBY and called:
            return self.register(self.properties)
        elif index == 13 and self.state == STANDBY and called:
            return token(0, 13, status)
        return []

    @staticmethod
    def register(value):
        bits = to_bits(value, 120)
        return [0, 0] + [1] * 6 + bits + to_bits(crc7(bits), 7) + [1]


# sigrok's words: name and remark of a command, the parts of its argument, and those of an answer in the shape of R1
TEXTS = {
    0: ('CMD0 (GO_IDLE_STATE)', 'Reset all SD cards', ['Stuff bits'], None),
    2: ('CMD2 (ALL_SEND_CID)', 'Ask card for CID number', ['Stuff bits'], None),
    3: ('CMD3 (SEND_RELATIVE_ADDR)', 'Ask card for new relative card address (RCA)', ['Stuff bits'],
        ['Card status bits', 'Relative card address', 'Response: R6']),
    8: ('CMD8 (SEND_IF_COND)', 'Send interface condition to card', ['Reserved', 'Supply voltage', 'Check pattern'],
        ['Response: R7', 'Reserved', 'Voltage accepted: 2.7-3.6V', 'Echo-back of check pattern']),
    9: ('CMD9 (SEND_CSD)', 'Send card-specific data (CSD)', ['RCA', 'Stuff bits'], None),
    13: ('CMD13 (SEND_STATUS)', 'Send card status register', ['RCA', 'Stuff bits'], ['Response: R1', 'Card status']),
    41: ('ACMD41 (SD_SEND_OP_COND)', 'Send HCS info and activate the card init process',
         ['VDD voltage window', 'S18R', 'Reserved', 'XPC', 'Reserved for eSD', 'Host capacity support info', 'Reserved'], None),
    55: ('CMD55 (APP_CMD)', 'Next command is an application-specific command', ['RCA', 'Stuff bits'], ['Response: R1', 'Card status'])}


def reading(bits, index, kind):
    """What sigrok has to say about a command (kind is None) or about an answer to it."""
    title, remark, parts, answer = TEXTS[index]
    name = title.split('(')[1][:-1]
    raw = [str(b) for b in bits]
    head = ['Start bit', 'Transmission: ' + ('host' if kind is None else 'card')]
    if kind == R2:
        return raw + head + ['Reserved', 'Argument', 'End bit', 'CID/CSD register', 'Response: R2']
    if kind == R3:
        return ['Response: R3'] + raw + head + ['Reserved', 'Argument', 'Reserved', 'End bit', 'OCR register']
    if kind == R1 and index == 55:
        name = 'Non-existant'                           # sigrok looks this answer up among the application commands
    fields = [f'Command: {name} ({index})', f'Argument: 0x{number(bits[8:40]):08x}', f'CRC: 0x{number(bits[40:47]):x}', 'End bit']
    return raw + head + fields + (answer if kind else parts + [f'{title}: {remark}'])


def report(bits, kind):
    """What the host has to get for an answer."""
    first = 8 if kind == R2 else 16
    return [number(bits[:first])] + [number(bits[i:i + 16]) for i in range(first, len(bits), 16)] + ([] if kind == R3 else [0])


@cocotb.test()
async def sdcard_sd(dut):
    """A large card and a small one. Then three things sigrok cannot judge: silence, answers with a wrong bit, a host that reads late."""
    b = Bench(dut)
    await b.up()
    r = random.Random(2)

    async def ask(index, argument, kind, half, words, late=0):
        await b.push(0, kind << 14 | index << 8 | half, argument >> 16, argument & 0xFFFF)
        await b.clk(late)
        return await b.pop(words) if words else []

    async def command(index, argument, kind, half=SLOW):
        """Returns the 32 bits after the first byte of the answer."""
        got = await ask(index, argument, kind, half, WORDS[kind])
        line.append((token(1, index, argument), index, None, half))
        if kind:
            answer = card.tokens[-1][1]
            assert got == report(answer, kind)
            line.append((answer, index, kind, half))
            return number(answer[8:40])

    for card, pattern in ((Card(r, large=1, busy=1), 0xAA), (Card(r, large=0, busy=2), r.getrandbits(8))):
        line = []
        await b.wr(2, 0, [0])
        b.dev, b.rec = [card], []
        await b.load('\n' + pathlib.Path(H, '..', 'trial', 'sdcard_sd.s').read_text())
        await command(0, 0, NONE)
        await command(8, 0x100 | pattern, R1)
        ready = 0
        while not ready:
            await command(55, 0, R1)
            ready = await command(41, 1 << 30 | 0xFF8000, R3) >> 31         # the host takes large cards and has 2.7 to 3.6 V
        await command(2, 0, R2)
        address = await command(3, 0, R1) >> 16
        await command(9, address << 16, R2, FAST)
        await command(13, address << 16, R1, FAST)
        await b.clk(400)                                # the 8 clocks after the last answer

        assert [bits for _, bits in card.tokens] == [bits for bits, *_ in line]
        rises = [i for i in range(1, len(b.rec)) if b.rec[i] >> 8 & ~b.rec[i - 1] >> 8 & 1]
        for (first, bits), (*_, kind, half) in zip(card.tokens, line):
            took, ideal = rises[first + len(bits) - 1] - rises[first], (len(bits) - 1) * 2 * half
            assert took == ideal if kind is None else ideal <= took < 1.02 * ideal      # the chip hands an answer on word by word
        got = sigrok(b.rec, 'sdcard_sd', {'cmd': 0, 'clk': 8}, ['raw-bits', 'fields', 'decoded-fields', 'commands'])
        assert got == [text for bits, index, kind, _ in line for text in reading(bits, index, kind)]

    b.rec = None
    assert await ask(13, (address ^ 1) << 16, R1, FAST, 1) == [0xFFFF]      # another card's address
    for index, kind, card.damage in ((13, R1, 20), (13, R1, 43), (13, R1, 47), (9, R2, 99)):
        assert (await ask(index, address << 16, kind, FAST, WORDS[kind]))[-1]
    card.damage = None
    got = await ask(9, address << 16, R2, FAST, WORDS[R2], late=8000)       # longer than the whole answer: the clock has to stand still
    assert got == report(card.tokens[-1][1], R2)
    assert not b.fight & 1
