#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Why a lane does not rewrite USB or CAN while they pass: how often does changing one data byte, and with it the checksum, change
the number of stuffed bits and so the length of the frame? Random frames with 8 data bytes.   python test/stuffing.py [frames]"""
import random
import sys


def crc(bits, poly, width, start):
    c = start
    for b in bits:
        c = (c << 1 ^ (poly if c >> width - 1 ^ b else 0)) & (1 << width) - 1
    return c


def number(value, width): return [value >> width - 1 - i & 1 for i in range(width)]


def stuffed(bits, run, ones_only):
    """How many bits are added when a bit is inserted after every run of equal bits (USB: of ones)."""
    added = count = 0
    last = None
    for b in bits:
        count = count + 1 if b == last or ones_only else 1
        if ones_only and not b: count = 0
        last = b
        if count == run:
            added, count, last = added + 1, 0 if ones_only else 1, 1 - b
    return added


def usb(data):
    bits = [b >> i & 1 for b in data for i in range(8)]
    check = [1 - b for b in number(crc(bits, 0x8005, 16, 0xFFFF), 16)]
    return stuffed([0, 0, 0, 0, 0, 0, 0, 1] + [b for i in (3, 12) for b in (i & 1, i >> 1 & 1, i >> 2 & 1, i >> 3 & 1)] + bits + check, 6, True)


def can(data, identifier):
    bits = [0] + number(identifier, 11) + [0, 0, 0] + number(8, 4) + [b for x in data for b in number(x, 8)]
    return stuffed(bits + number(crc(bits, 0x4599, 15, 0), 15), 5, False)


r, n = random.Random(1), int(sys.argv[1]) if len(sys.argv) > 1 else 100_000
moved = [0, 0]
for _ in range(n):
    old, identifier = [r.randrange(256) for _ in range(8)], r.randrange(2048)
    new = list(old)
    new[r.randrange(8)] ^= r.randrange(1, 256)
    moved[0] += usb(old) != usb(new)
    moved[1] += can(old, identifier) != can(new, identifier)
print(f'one-byte edits that change the length of the frame: USB {100 * moved[0] / n:.1f} %, CAN {100 * moved[1] / n:.1f} %')
