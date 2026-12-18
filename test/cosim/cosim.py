#!/usr/bin/env python3
"""Random programs: RTL and reference model must agree on every register, flag and pin, every clock.
   cosim.py [seeds] [clocks] [first seed]"""
import collections, os, random, subprocess, sys, tempfile
from concurrent.futures import ProcessPoolExecutor
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H + '/../../sw')
from ssmodel import Core

def gen(R):
    """Biased random words: every opcode, mostly short waits, branches that stay inside the thread's quarter."""
    im = []
    for a in range(512):
        base = a & 0x180
        op = R.choice([0] * 9 + [1] + [3] * 6 + [4] * 4 + [5, 6, 7, 8, 9, 10, 11, 12] + [13] * 3 + [14, 15])
        w = R.getrandbits(28)
        if op == 0:
            w = w & ~3
            if R.random() < .5: w &= ~(3 << 26)
        elif op == 1: w = w & 0x03E00000 | 1 << 20 | R.randrange(0, 6)
        elif op == 4: w = w & ~0x1FF | base | R.randrange(128)
        elif op == 5: w = w & ~0x1FF | base | R.randrange(128)
        elif op == 6 and R.random() < .8: op, w = 3, w
        elif op == 9 and R.random() < .6: w = w & ~(7 << 19) | R.randrange(4) << 19
        elif op == 10 and R.random() < .5: op, w = 4, 8 << 24 | base | R.randrange(128)
        elif op == 11 or op == 12: pass
        elif op == 13:
            ix = R.choice([0, 0, 0, 1, 2, 2, 3, 3, 4, 7])
            v = {0: R.choice([0, 1, 4, 5, 6, 7, 8, 9, 11, 16, 23]), 2: R.randrange(0, 14)}.get(ix, R.getrandbits(16))
            w = ix << 22 | (1 << 17 if ix in (0, 2) or R.random() < .6 else 0) | R.randrange(8) << 19 | v
        elif op == 14: w = w & ~(63 << 19) | R.choice([0, 1, 2, 3, 4, 9]) << 19
        elif op == 15:
            sub = R.choice([0, 2, 2, 3, 4, 4, 5] if R.random() < .97 else [1, 9])
            w = w & 0x00FFFFFF | sub << 24
        if R.random() < .001: op = 2
        im.append(op << 28 | w & 0x0FFFFFFF)
    return im

def line(c):
    def rx(r):
        x = 0
        for v in r: x = ((x << 1 | x >> 15) & 0xFFFF) ^ v
        return x
    T = c.th; nib = lambda f: sum(int(bool(f(t))) << t.n for t in T)
    cat = lambda it, w: ''.join(f'{v:0{w}x}' for v in reversed(list(it)))
    pc = sum(t.pc << 9 * t.n for t in T)
    fl = ''.join(f'{nib(f):x}' for f in (lambda t: t.tp, lambda t: t.ep, lambda t: t.np, lambda t: t.late, lambda t: t.ovr, lambda t: t.ill))
    return (f'{c.fv:04x} {c.fe:04x} {c.od:02x} {pc:09x} {nib(lambda t: t.run):04b} {rx(T[0].r):04x} {rx(T[1].r):04x} {rx(T[2].r):04x} {rx(T[3].r):04x} '
            f'{nib(lambda t: t.Z):x}{nib(lambda t: t.C):x} {cat((t.lc for t in T), 2)} {cat(c.cnt, 4)} {fl} {nib(lambda t: t.arm):x}{nib(lambda t: t.inp):x} {c.irq} {len(c.oq):x}')

def one(a):
    seed, N, vvp = a
    R = random.Random(seed); im = gen(R)
    stim, p = [], 0
    rate = R.choice([.02, .1, .3])
    for _ in range(N):
        if R.random() < rate: p ^= 1 << R.randrange(13)
        stim.append(p)
    mask = [R.choice([0x3FFF, R.getrandbits(14)]) for _ in range(4)]; entry = (0, 128, 256, 384)
    with tempfile.TemporaryDirectory() as d:
        open(d + '/im.hex', 'w').write('\n'.join(f'{w:08x}' for w in im)); open(d + '/stim.hex', 'w').write('\n'.join(f'{s:04x}' for s in stim))
        e = sum(v << 9 * i for i, v in enumerate(entry)); m = sum(v << 14 * i for i, v in enumerate(mask))
        # Both lanes belong to thread 0 in hardware. Keep it inside its own quarter, without lane instructions.
        for i in range(128):
            o = im[i] >> 28
            if o in (6, 11, 12): im[i] = 0xF0000000
            if o == 4 and im[i] >> 24 & 15 >= 10: im[i] &= ~(8 << 24)
            if o == 0 and i < 8: im[i] &= ~32
        im[127] = 0x40000000
        open(d + '/im.hex', 'w').write('\n'.join(f'{w:08x}' for w in im))
        open(d + '/cfg.hex', 'w').write(f'{e:x} {m:x} 0\n')
        subprocess.run(['vvp', '-n', vvp, f'+dir={d}', f'+n={N}'], check=True, stdout=subprocess.DEVNULL)
        rtl = open(d + '/rtl.txt').read().split('\n')
    c = Core(im, mask, entry); ops = collections.Counter()
    for n in range(N):
        if c.ph in c.slots and c.th[c.ph].run: ops[c.slots[c.ph] >> 28] += 1
        c.clock(stim[n], 15 if n == 0 else 0)
        L = line(c)
        if L != rtl[n]:
            return seed, n, f'clock {n} ph {c.ph}\n prev {line_prev}\n model {L}\n rtl   {rtl[n]}', ops
        line_prev = L
    return seed, None, '', ops

if __name__ == '__main__':
    K, N, F = (int(x) for x in (sys.argv[1:] + ['256', '4000', '1'][len(sys.argv) - 1:]))
    src = [f'{H}/../../src/{f}' for f in ('ss_core.v', 'ss_lane.v', 'ss_mem.v')]
    vvp = tempfile.mktemp('.vvp')
    subprocess.run(['iverilog', '-g2012', '-DSS_SIMMEM', '-DSIM', '-o', vvp, *([f'-D{os.environ["SSDEF"]}'] if 'SSDEF' in os.environ else []), H + '/tb_core.v', *src], check=True)
    bad, ops = 0, collections.Counter()
    with ProcessPoolExecutor(min(24, os.cpu_count())) as ex:
        for s, n, msg, o in ex.map(one, [(F + i, N, vvp) for i in range(K)]):
            ops += o
            if n is not None:
                bad += 1
                if bad <= 2: print(f'seed {s}: {msg}')
    os.unlink(vvp)
    print(f'{K - bad}/{K} programs match over {N} clocks each; slots per opcode {dict(sorted(ops.items()))}')
    sys.exit(bad != 0)
