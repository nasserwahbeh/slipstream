# SPDX-License-Identifier: Apache-2.0
"""FlexRay: the chip is a node that sends frames at 10 Mbit/s, the highest rate in ISO 17458, the FlexRay standard, and the decoder's
default. The host puts indicator bits, frame ID, length, cycle and payload into data memory. The chip makes the header CRC, the frame CRC
and everything between the bytes. Nobody answers on this bus. sigrok checks the levels of the first byte start sequence only, so the test
itself checks all of them and the frame end sequence, that every bit lasts 6 clocks, that the transmitter is enabled for exactly the
frame, and that 11 bits of silence follow. The decoder's row of raw bits is left out, because it repeats the fields."""
import random

import cocotb

from bench import *
from judge import sigrok

BIT = 6                                                 # clocks
START_BITS = 9                                          # the transmission start sequence, whose length each network sets for itself
CHANNELS = {'A': (0xFEDCBA, {}), 'B': (0xABCDEF, {'A1': 0xE6, 'A2': 0x8B, 'A3': 0xFC})}


def to_bits(value, n):
    return [value >> n - 1 - i & 1 for i in range(n)]


def crc(bits, width, poly, value):
    for b in bits:
        feedback = value >> width - 1 ^ b
        value = (value << 1 ^ (poly if feedback else 0)) & (1 << width) - 1
    return value


CHECK = [b for c in b'123456789' for b in to_bits(c, 8)]            # with the check values from the CRC catalogue, reveng.sourceforge.io
assert crc(CHECK, 11, 0x385, 0x01A) == 0x5A3
assert [crc(CHECK, 24, 0x5D6DCB, start) for start, _ in CHANNELS.values()] == [0x7979BD, 0x1F23B8]


def reading(channel, preamble, sync, startup, ident, cycle, words):
    """What sigrok has to say about one frame."""
    data = b''.join(w.to_bytes(2, 'big') for w in words)
    checked = [sync, startup] + to_bits(ident, 11) + to_bits(len(words), 7)
    header_crc = crc(checked, 11, 0x385, 0x01A)
    frame = [0, preamble, 1] + checked + to_bits(header_crc, 11) + to_bits(cycle, 6) + [b for c in data for b in to_bits(c, 8)]
    frame_crc = crc(frame, 24, 0x5D6DCB, CHANNELS[channel][0])
    return ['Transmission start sequence', 'FSS', 'Reserved bit: 0', f'Payload preamble indicator: {preamble}',
            'Null frame indicator: data frame', f'Sync frame indicator: {sync}', f'Startup frame indicator: {startup}',
            f'Frame ID: {ident}', f'Payload length: {len(words)}', f'Header CRC: 0x{header_crc:X} (OK)', f'Cycle: {cycle}',
            *(f'Data byte {i}: 0x{c:02x}' for i, c in enumerate(data)),
            f'Frame CRC: 0x{frame_crc:X} (OK)', 'Frame end sequence', 'Channel idle delimiter']


@cocotb.test()
async def flexray(dut):
    """Channel A: a startup frame, the longest frame there is and one without payload, all three queued at once. Channel B: the last two."""
    b = Bench(dut)
    await b.up()
    r = random.Random(1)
    words = lambda n: [r.getrandbits(16) for _ in range(n)]
    frames = [(0, 1, 1, r.randrange(1, 1024), r.randrange(64), words(4)),
              (1, 0, 0, 1023, 63, words(127)),
              (0, 1, 0, r.randrange(1, 1024), r.randrange(64), [])]
    for channel, sent in (('A', frames), ('B', frames[1:])):
        await b.wr(2, 0, [0])
        await b.load('\n' + pathlib.Path(H, '..', 'trial', 'flexray.s').read_text(), **CHANNELS[channel][1])
        addresses, end = [], 0
        for preamble, sync, startup, ident, cycle, payload in sent:
            await b.wr(1, end, [preamble << 14 | 1 << 13 | sync << 12 | startup << 11 | ident, len(payload) << 9 | cycle, *payload])
            addresses.append(end)
            end += 2 + len(payload)
        b.rec = []
        await b.wr(3, 0, addresses)
        lengths = [(START_BITS + 1 + 10 * (8 + 2 * len(payload)) + 2) * BIT for *_, payload in sent]
        await b.clk(sum(lengths) + 1500 * len(sent))

        txd = [x >> 8 & 1 for x in b.rec]
        txen = [x >> 9 & 1 for x in b.rec]
        edges = [i for i in range(1, len(txen)) if txen[i] != txen[i - 1]]
        starts, ends = edges[::2], edges[1::2]
        assert [e - s for s, e in zip(starts, ends)] == lengths
        assert all(s - e >= 11 * BIT for e, s in zip(ends, starts[1:]))
        assert all(d for d, off in zip(txd, txen) if off)
        for s, e in zip(starts, ends):
            assert all((i - s) % BIT == 0 for i in range(s, e) if txd[i] != txd[i - 1])
            bits = txd[s:e:BIT]
            body = bits[START_BITS + 1:-2]
            assert bits[:START_BITS + 1] == [0] * START_BITS + [1]
            assert all(body[i:i + 2] == [1, 0] for i in range(0, len(body), 10))        # before every byte
            assert bits[-2:] == [0, 1]

        got = sigrok(b.rec, 'flexray', {'channel': 8}, ['fields', 'warnings'], {'channel_type': channel})
        assert got == [text for frame in sent for text in reading(channel, *frame)]
