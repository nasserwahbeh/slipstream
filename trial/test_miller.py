# SPDX-License-Identifier: Apache-2.0
"""Modified Miller code, which is what sigrok's miller decoder reads by default: an NFC reader sends it to a type A card. The chip plays the
sender (uo2) at real speed, 13.56 MHz / 128 = 105.9 kbit/s. The decoder's default is 106000. The host gives only the bytes.

Rules from ECMA-340 (NFCIP-1): 9.2.1 for the bit rate, the code and the pause of 2 to 3 us, 11.2.1.5 for the frames, annex A for the CRC.
The second message is the example of that annex, compared with the bits printed there. The test also measures every pause and its place."""
import cocotb

from bench import *
from judge import sigrok

SOURCE = '\n' + pathlib.Path(H, '..', 'trial', 'miller.s').read_text()
BIT = 60e6 / (13.56e6 / 128)                     # clocks
EXAMPLE = '0 01001000 1 00101100 0 01100100 0 11110011 1 0'       # start, 12, 34, CRC 26 CF, end, each byte with its parity


def crc_a(data):
    crc = 0x6363
    for bit in bits_lsb(data):
        crc = crc >> 1 ^ (0x8408 if (crc ^ bit) & 1 else 0)
    return crc.to_bytes(2, 'little')


def standard_frame(data):
    bits = [0]
    for byte in data + crc_a(data):
        bits += bits_lsb([byte]) + [1 - byte.bit_count() % 2]
    return bits + [0]


def check_pauses(record):
    line = [word >> 8 & 1 for word in record]
    falls = [i for i in range(1, len(line)) if line[i] < line[i - 1]]
    rises = [i for i in range(1, len(line)) if line[i] > line[i - 1]]
    assert len(falls) == len(rises)
    assert all(120 <= rise - fall <= 180 for fall, rise in zip(falls, rises))       # 2 to 3 us
    first = last = falls[0]
    for fall in falls:
        if fall - last > 3 * BIT:
            assert fall - last >= 7000 / 13.56 * 60                                 # the silence between two frames
            first = fall
        halves = (fall - first) / (BIT / 2)
        assert abs(halves - round(halves)) < 0.01                                   # 50 ns
        last = fall


@cocotb.test()
async def miller(dut):
    b = Bench(dut)
    await b.up()
    await b.load(SOURCE)
    b.rec = []
    select = bytes.fromhex('93 70 04 A2 3B 5C C1')       # select the card with the number 04 A2 3B 5C
    await b.push(0, 0x8000 | 0x26)                       # REQA: is any card there?
    await b.push(0, 2, 0x12, 0x34)
    await b.push(0, len(select), *select)
    await b.clk(int(BIT * 150) + 3 * 219 * 142)
    got = sigrok(b.rec, 'miller', {'data': 8}, ['bit', 'bitstring'], every=4)
    dut._log.info(f'sigrok: {got}')
    expected = []
    for bits in [0, 0, 1, 1, 0, 0, 1, 0, 0], [int(c) for c in EXAMPLE if c != ' '], standard_frame(select):
        text = ''.join(map(str, bits))
        expected += list(text) + [''.join(c + ' ' * (i % 4 == 3) for i, c in enumerate(text))]
    assert got == expected
    check_pauses(b.rec)
