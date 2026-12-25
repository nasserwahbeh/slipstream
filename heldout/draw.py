#!/usr/bin/env python3
"""Pick 8 protocols from pool.txt. The seed is the SHA-256 of the RTL at the moment of the draw (commit FROZEN), so anyone can
repeat it: python heldout/draw.py. The order of pool.txt matters: the same names in another order give other protocols.
The RTL was corrected later. CHANGES.md lists every change; none was made for a drawn protocol, and the programs are untouched."""
import hashlib, os, random, subprocess, sys

H = os.path.dirname(os.path.abspath(__file__))
FROZEN = 'd229949f5e139494bbf7cb1360f25f956d064568'
h = hashlib.sha256()
for f in ('project.v', 'ss_core.v', 'ss_host.v', 'ss_lane.v', 'ss_mem.v'):
    r = subprocess.run(['git', 'show', f'{FROZEN}:src/{f}'], cwd=H, capture_output=True)
    if r.returncode:
        sys.exit(f'commit {FROZEN[:7]} is not here: clone the repository with its full history')
    h.update(r.stdout.replace(b'\r\n', b'\n'))
print('RTL SHA-256', h.hexdigest())
pool = open(H + '/pool.txt', encoding='utf8').read().split('\n')[:20]
for p in sorted(random.Random(h.hexdigest()).sample(pool, 8)):
    print(' -', p)
