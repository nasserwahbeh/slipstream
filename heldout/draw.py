#!/usr/bin/env python3
"""Pick 8 protocols from pool.txt. The seed is the SHA-256 of the frozen RTL, so the draw cannot be steered without
changing the chip, and anyone can repeat it: python heldout/draw.py"""
import hashlib, os, random
H = os.path.dirname(os.path.abspath(__file__)); h = hashlib.sha256()
for f in ('project.v', 'ss_core.v', 'ss_host.v', 'ss_lane.v', 'ss_mem.v'): h.update(open(f'{H}/../src/{f}', 'rb').read().replace(b'\r\n', b'\n'))
print('RTL SHA-256', h.hexdigest()); pool = open(H + '/pool.txt').read().split('\n')[:20]
for p in sorted(random.Random(h.hexdigest()).sample(pool, 8)): print(' -', p)
