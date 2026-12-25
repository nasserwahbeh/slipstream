#!/usr/bin/env python3
"""Random programs, pins and host activity: RTL and reference model must agree on every register, flag, queue, memory output
and pin, on every clock, and on the whole data memory at the end.

    cosim.py [seeds] [clocks] [first seed]

The host stops and starts threads at any pipeline phase, writes and reads both memories, pushes, pops and clears the interrupt,
all at random. A quarter of the seeds leave the host quiet, so that programs also run for long stretches undisturbed."""
import collections
import os
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor

H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, H + '/../../sw')
from ssmodel import Core, Host


def program(R):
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
        elif op == 6 and R.random() < .8: op = 3
        elif op == 9 and R.random() < .6: w = w & ~(7 << 19) | R.randrange(4) << 19
        elif op == 10 and R.random() < .5: op, w = 4, 8 << 24 | base | R.randrange(128)
        elif op == 13:
            ix = R.choice([0, 0, 0, 1, 2, 2, 3, 3, 4, 7, R.randrange(16, 64)])
            v = {0: R.choice([0, 1, 4, 5, 6, 7, 8, 9, 11, 16, 23]), 2: R.randrange(0, 14)}.get(ix, R.getrandbits(16))
            w = ix << 22 | (1 << 17 if ix in (0, 2) or R.random() < .6 else 0) | R.randrange(8) << 19 | v
        elif op == 14: w = w & ~(63 << 19) | R.choice([0, 1, 2, 3, 4, 9, R.randrange(16, 48), R.randrange(16, 64)]) << 19
        elif op == 15:
            sub = R.choice([0, 2, 2, 3, 4, 4, 5] if R.random() < .97 else [1, 9])
            w = w & 0x00FFFFFF | sub << 24
        if R.random() < .001: op = 2
        im.append(op << 28 | w & 0x0FFFFFFF)
    # Both lanes belong to thread 0 and are not in the model: keep it in its own quarter, without lane instructions.
    # The other threads do use them, and must find that they reach nothing.
    for i in range(128):
        op = im[i] >> 28
        if op in (6, 11, 12) or op == 13 and im[i] >> 22 & 63 > 15 or op == 14 and im[i] >> 19 & 63 > 15: im[i] = 0xF0000000
        if op == 4 and im[i] >> 24 & 15 >= 10: im[i] &= ~(8 << 24)
        if op == 0 and i < 8: im[i] &= ~32
    im[127] = 0x40000000
    return im


def trace(c):
    """One line per clock, in the format of tb_core.v."""
    def fold(regs):
        x = 0
        for v in regs: x = ((x << 1 | x >> 15) & 0xFFFF) ^ v
        return x

    T = c.th
    bits = lambda f: sum(int(bool(f(t))) << t.n for t in T)
    words = lambda it, w: ''.join(f'{v:0{w}x}' for v in reversed(list(it)))
    known = lambda v, w: 'x' * w if v is None else f'{v:0{w}x}'
    flags = ''.join(f'{bits(f):x}' for f in (lambda t: t.tp, lambda t: t.ep, lambda t: t.np, lambda t: t.late, lambda t: t.ovr, lambda t: t.ill))
    return ' '.join((
        f'{c.fv:04x} {c.fe:04x} {c.od:02x} {sum(t.pc << 9 * t.n for t in T):09x} {bits(lambda t: t.run):04b}',
        ' '.join(f'{fold(t.r):04x}' for t in T),
        f'{bits(lambda t: t.Z):x}{bits(lambda t: t.C):x} {words((t.lc for t in T), 2)} {words(c.cnt, 4)} {flags}',
        f'{bits(lambda t: t.arm):x}{bits(lambda t: t.inp):x} {c.irq} {len(c.oq):x} {c.ack[0]}{c.ack[1]}{c.ack[2]}',
        f'{words((len(q) for q in c.q), 1)} {known(c.imq, 8)} {known(c.dmq, 4)}'))


def host_actions(R, c, n, stopped, spare, act):
    """What the host does in clock n. A thread is started again only 7 clocks after it stopped; SPI cannot be faster."""
    h = Host()
    for i, t in enumerate(c.th):
        if t.run:
            if R.random() < act * .05: h.stop |= 1 << i
            stopped[i] = n
        elif n - stopped[i] > 6 and (R.random() < act or n < 8): h.start |= 1 << i
    if R.random() < act:
        a = R.randrange(512)
        h.im = (R.random() < .5, a, spare[a])
    if R.random() < act: h.dm = (R.random() < .5, R.randrange(1024), R.getrandbits(16))
    if R.random() < act: h.push = (R.randrange(4), R.getrandbits(16))
    h.pop, h.irqclr = int(R.random() < act), int(R.random() < act)
    return h


def pack(pins, h):
    w = pins | h.start << 13 | h.stop << 17 | h.irqclr << 21 | h.pop << 112
    if h.im: w |= h.im[2] << 22 | h.im[1] << 54 | h.im[0] << 63 | 1 << 64
    if h.dm: w |= h.dm[2] << 65 | h.dm[1] << 81 | h.dm[0] << 91 | 1 << 92
    if h.push: w |= h.push[1] << 93 | h.push[0] << 109 | 1 << 111
    return w


def one(job):
    seed, clocks, vvp = job
    R = random.Random(seed)
    im, spare = program(R), program(R)
    mask = [R.choice([0x3FFF, R.getrandbits(14)]) for _ in range(4)]
    entry = (R.randrange(8), 128 + R.randrange(100), 256 + R.randrange(100), 384 + R.randrange(100))
    c = Core(im, mask, entry)
    for t in c.th: t.run = 0
    toggle, act = R.choice([.02, .1, .3]), R.choice([0, .02, .1, .4])
    pins, stopped, stim, want, seen = 0, [-9] * 4, [], [], collections.Counter()
    for n in range(clocks):
        if R.random() < toggle: pins ^= 1 << R.randrange(13)
        h = host_actions(R, c, n, stopped, spare, act)
        if c.ph in c.slots and c.th[c.ph].run: seen[c.slots[c.ph] >> 28] += 1
        for k in ('start', 'stop', 'im', 'dm', 'push', 'pop'): seen[k] += bool(getattr(h, k))
        stim.append(pack(pins, h))
        c.clock(pins, h)
        want.append(trace(c))
    with tempfile.TemporaryDirectory() as d:
        put = lambda name, text: open(f'{d}/{name}', 'w').write(text + '\n')
        put('im.hex', '\n'.join(f'{w:08x}' for w in im))
        put('stim.hex', '\n'.join(f'{w:040x}' for w in stim))
        put('cfg.hex', f'{sum(v << 9 * i for i, v in enumerate(entry)):x} {sum(v << 14 * i for i, v in enumerate(mask)):x}')
        subprocess.run(['vvp', '-n', vvp, f'+dir={d}', f'+n={clocks}'], check=True, stdout=subprocess.DEVNULL)
        rtl = open(d + '/rtl.txt').read().split('\n')
    for n in range(clocks):
        if want[n] != rtl[n]:
            return seed, f'clock {n}\n before {want[n - 1]}\n model  {want[n]}\n rtl    {rtl[n]}', seen
    if [int(v, 16) for v in rtl[clocks:clocks + 1024]] != c.dm: return seed, 'data memory differs at the end', seen
    return seed, None, seen


def main():
    a = [int(x) for x in sys.argv[1:]]
    count, clocks, first = a + [256, 4000, 1][len(a):]
    model = H + '/../sram_model/RM_IHPSG13_1P_'
    src = [f'{H}/../../src/{f}.v' for f in ('ss_core', 'ss_lane', 'ss_mem')]
    src += [model + f + '.v' for f in ('512x32_c2_bm_bist', '1024x16_c2_bm_bist', 'core_behavioral_bm_bist')]
    vvp = tempfile.mktemp('.vvp')
    subprocess.run(['iverilog', '-g2012', '-DFUNCTIONAL', '-DSIM', '-o', vvp, H + '/tb_core.v', *src], check=True)
    bad, seen = 0, collections.Counter()
    with ProcessPoolExecutor(min(24, os.cpu_count())) as ex:
        for seed, msg, s in ex.map(one, [(first + i, clocks, vvp) for i in range(count)]):
            seen += s
            if msg:
                bad += 1
                if bad <= 2: print(f'seed {seed}: {msg}')
    os.unlink(vvp)
    ops = {k: seen[k] for k in range(16)}
    print(f'{count - bad}/{count} programs match over {clocks} clocks each; slots per opcode {ops}')
    print('host actions: ' + ', '.join(f'{seen[k]} {n}' for k, n in dict(start='starts', stop='stops', im='program memory', dm='data memory', push='pushes', pop='pops').items()))
    sys.exit(bad != 0)


if __name__ == '__main__':
    main()
