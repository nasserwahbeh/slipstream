# SPDX-License-Identifier: Apache-2.0
"""T55xx RFID tags, at real speed. The chip plays the reader: it makes the 125 kHz field for the tag (uo2) and writes by leaving it out for
short gaps. sigrok reads that field.

Timing from Microchip's ATA5577C data sheet DS70005357B, section 4.12.1 and tables 4-5 and 7-1, for the fixed bit length protocol: 24 field
clocks between two gaps are a 0 and 56 are a 1. There a write gap lasts 8 to 20 field clocks. sigrok's default asks for more than 20 from edge to edge,
so the program leaves out exactly 20, which are 20.5 between the edges. The model of the tag measures every half wave, gap and bit."""
import cocotb

from bench import *
from judge import sigrok

SOURCE = '\n' + pathlib.Path(H, '..', 'trial', 't55xx.s').read_text()
FC = 480                                         # a field clock in clocks of the chip
ROWS = ['bit_value', 'start_gap', 'write_gap', 'write_mode_exit', 'bit', 'opcode', 'lock', 'data', 'password', 'address', 'bitrate']


def tag(record, password):
    """What the tag programs, as page, lock bit, data and block, and for how many field clocks the field then stays on."""
    coil = [word >> 8 & 1 for word in record]
    edges = [i for i in range(1, len(coil)) if coil[i] != coil[i - 1]]
    field, gaps, begin = [], [], edges[0]
    for a, b in zip(edges, edges[1:]):
        if b - a > 2 * FC:
            assert coil[a] == 0
            field.append((a - begin) / FC + 0.5)
            gaps.append((b - a) / FC - 0.5)
            begin = b
        else:
            assert abs(b - a - FC / 2) <= 1      # 125 kHz
    field.append((edges[-1] - begin) / FC + 0.5)
    assert field[0] >= 375                       # 3 ms to start
    assert 8 <= gaps[0] <= 50 and all(8 <= gap <= 20 for gap in gaps[1:])
    assert all(16 <= time <= 32 or 48 <= time <= 64 for time in field[1:-1])
    bits = ''.join('1' if time > 40 else '0' for time in field[1:-1])
    assert bits[0] == '1' and bits[2:-36] == ('' if password is None else f'{password:032b}')
    return (int(bits[1]), int(bits[-36]), int(bits[-35:-3], 2), int(bits[-3:], 2)), field[-1]


async def write(dut, block, data, lock=0, password=None, finish=True):
    """Sends one write command to page 0. Returns what sigrok reads and what it should read, up to the address."""
    b = Bench(dut)
    await b.up()
    await b.load(SOURCE)
    b.rec = []
    command = lock << 3 | block
    words = [data >> 16, data & 0xFFFF]
    bits = f'10{lock}{data:032b}{block:03b}'
    fields = ['Opcode: 10', f'Lock: {lock}', f'Data: {data:X}', f'Addr: {block}']
    if password is not None:
        command |= 32
        words = [password >> 16, password & 0xFFFF] + words
        bits = f'10{password:032b}' + bits[2:]
        fields.insert(1, f'Password: {password:X}')
    await b.push(0, command, *words)
    await b.clk(FC * (375 + 30 + sum(20 + (56 if bit == '1' else 24) for bit in bits) + 70) - len(b.rec))
    if finish:
        assert await b.pop(limit=1200) == [command]
    got = sigrok(b.rec, 't55xx', {'data': 8}, ROWS, every=20)
    dut._log.info(f'sigrok: {got}')
    written, time = tag(b.rec, password)
    assert written == (0, lock, data, block)
    assert time >= (750 if finish else 64)       # 6 ms to program
    return got, ['Start gap'] + [text for bit in bits for text in ('Write gap', bit, 'Bit')] + ['Write mode exit'] + fields


@cocotb.test()
async def t55xx(dut):
    """The usual configuration for a tag that is to behave like an EM4100. sigrok explains the bits of block 0."""
    got, expected = await write(dut, 0, 0x00148040)
    assert got == expected + ['Safer Key: 0', 'Data Bit Rate: RF/64', 'Modulation: Manchester', 'PSK-CF: RF/2', 'AOR: 0', 'Max-Block: 2',
                              'PWD: 0', 'ST-sequence terminator: 0', 'POR delay: 0']


@cocotb.test()
async def t55xx_password(dut):
    """A tag that wants a password first, and a block that is locked for good. It ends with the command, to save time: the other test sees
    how long the field stays on for programming."""
    got, expected = await write(dut, 5, 0x80402010, lock=1, password=0x10204081, finish=False)
    assert got == expected
