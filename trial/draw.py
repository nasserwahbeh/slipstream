#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Pick twelve protocols from pool.txt with a public random number: python trial/draw.py"""
import json
import pathlib
import random
import urllib.request

CHAIN = '8990e7a9aaed2ffed73dbd7092123d6f289930540d7651336225dc172e51b2ce'         # drand's default network, one round every 30 s
ROUND = 6758816                 # published on 25 December 2026 at 10:45:00 UTC

here = pathlib.Path(__file__).resolve().parent
request = urllib.request.Request(f'https://api.drand.sh/{CHAIN}/public/{ROUND}', headers={'User-Agent': 'curl/8'})
with urllib.request.urlopen(request) as reply:
    value = json.load(reply)['randomness']
print(f'round {ROUND}, randomness {value}')
for name in sorted(random.Random(value).sample((here / 'pool.txt').read_text().split(), 12)):
    print(' -', name)
