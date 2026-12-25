#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The assembler against an encoder written only from the tables of docs/SPEC.md section 4, then texts that must be rejected or must mean
exactly what they say.    test/asm_fuzz.py [instructions]"""
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'sw'))
from ssasm import AsmError, assemble

R = random.Random(7)
ALU = 'mov add sub and or xor shl shr cmp crc rcl rcr swap tst adc rev'.split()
JUMP = dict(jmp=0, jz=1, jnz=2, jc=3, jnc=4, djnz=7, jq=8, joq=9, jrx0=10, jrx1=11, jact0=12, jact1=13, jtx0=14, jtx1=15)
IN = {**{f'uio{i}': i for i in range(8)}, **{f'ui{i}': i + 5 for i in range(3, 8)}}
OUT = {**{f'uio{i}': i for i in range(8)}, **{f'uo{i}': i + 6 for i in range(2, 8)}}
CFG = dict(period=0, frac=1, phase=2, evt=3, od=4)
GET = dict(now=0, flags=1, etime=2, pins=3, tid=4)
for lane in (0, 1):
    names = 'mode pins per pfrac gap sof lag polyl polyh width epos edat fpos cmd'.split()
    CFG |= {f'l{lane}.{n}': 16 * (lane + 1) + i for i, n in enumerate(names)}
    GET |= {f'l{lane}.{n}': 16 * (lane + 1) + i for i, n in enumerate('stat ipos opos rl rh sl sh'.split())}
RANGE = dict(frac=256, pfrac=256, evt=128, od=256, lag=48, width=33, pins=0x4000, fpos=0x4000, cmd=16)     # smaller than 16 bits


def reg(): return R.randrange(8)
def pick(table): return R.choice(list(table))
def number(v): return R.choice([str(v), hex(v), f'{v - 3} + 3' if v >= 3 else str(v), f'({v} << 1) >> 1'])


def pin(pc):
    sync, r, uses_r = R.randrange(4), reg(), False
    w, text, acts = sync << 26, [], []
    for _ in range(R.randrange(3)):
        a = R.choice([1, 2, 3, 4, 5, 6, 7])
        if a == 6 and 6 in acts: a = 7                                                                    # one input at most
        p = pick(IN if a == 6 else OUT)
        w |= ((IN if a == 6 else OUT)[p] << 3 | a) << (12 if acts else 19)
        acts.append(a)
        uses_r |= a in (4, 5, 6)
        text.append(p + ['', '=0', '=1', '=~', f'=out(r{r})', f'=outn(r{r})', f'=in(r{r})', '=z'][a])
    for name, bit in (('msb', 8), ('sh', 7), ('phase', 6)):
        if R.random() < .4:
            text.append(name)
            w |= 1 << bit
    if R.random() < .3:
        back = R.randrange(min(8, pc + 1))
        text.append(f'loop {pc - back}')
        w |= 1 << 5 | back << 2
    return 'pin' + ['', '.t', '.e', '.n'][sync] + ' ' + ', '.join(text), w | (r << 9 if uses_r else 0)


def wait(pc):
    p, level, v = pick(IN), R.randrange(2), R.getrandbits(16)
    w = 1 << 28 | IN[p] << 22 | level << 21
    return (f'wait {p}, {level}', w) if R.random() < .5 else (f'wait {p}, {level}, {number(v)}', w | 1 << 20 | v)


def alu(pc):
    f, d, s, v = R.randrange(16), reg(), reg(), R.getrandbits(16)
    if f in (6, 7): v &= 15
    w = 3 << 28 | d << 25 | f << 18
    if f in (10, 11): return f'{ALU[f]} r{d}', w | 1 << 17                                                  # no second operand
    return (f'{ALU[f]} r{d}, r{s}', w | s << 22) if R.random() < .5 else (f'{ALU[f]} r{d}, {number(v)}', w | 1 << 17 | v)


def jump(pc):
    a, d = R.randrange(512), reg()
    k = R.randrange(5)
    if k < 2:
        n = pick(JUMP)
        return f'{n} {number(a)}', 4 << 28 | JUMP[n] << 24 | a
    if k == 2:
        n, p = R.choice([('jhi', 5), ('jlo', 6)]), pick(IN)
        return f'{n[0]} {p}, {a}', 4 << 28 | n[1] << 24 | IN[p] << 16 | a
    return (f'jal r{d}, {a}', 5 << 28 | d << 25 | a) if k == 3 else (f'jr r{d}', 6 << 28 | d << 22)


def memory(pc):
    d, s, v = reg(), reg(), R.randrange(1024)
    m = f'[r{s}+{v}]' if v else f'[r{s}]'
    return (f'ld r{d}, {m}', 7 << 28 | d << 25 | s << 22 | v) if R.random() < .5 else (f'st {m}, r{d}', 8 << 28 | d << 25 | s << 22 | v)


def queue(pc):
    r, t, lane = reg(), R.randrange(5), R.randrange(2)
    return R.choice([(f'push {["t0", "t1", "t2", "t3", "host"][t]}, r{r}', 9 << 28 | r << 22 | t << 19), (f'pop r{r}', 10 << 28 | r << 25),
                     (f'lput {lane}, r{r}', 11 << 28 | r << 22 | lane << 21), (f'lget r{r}, {lane}', 12 << 28 | r << 25 | lane << 21)])


def config(pc):
    r = reg()
    if R.random() < .3:
        n = pick(GET)
        return f'get r{r}, {n}', 14 << 28 | r << 25 | GET[n] << 19
    n = pick(CFG)
    v = R.randrange(RANGE.get(n.split('.')[-1], 65536))
    w = 13 << 28 | CFG[n] << 22
    return (f'cfg {n}, r{r}', w | r << 19) if R.random() < .5 else (f'cfg {n}, {number(v)}', w | 1 << 17 | v)


def misc(pc):
    k, r, v = R.randrange(6), reg(), R.randrange(256)
    name, w = ['nop', 'halt', 'trst', 'irq', 'lc', 'clr'][k], 15 << 28 | k << 24
    if name != 'lc': return name, w
    return (f'lc r{r}', w | r << 19) if R.random() < .5 else (f'lc {v}', w | 1 << 17 | v)


REJECTED = {
    'an address below 0': 'nop\n.org -1\n halt', 'an address above 511': '.org 512\n halt', '513 instructions': ' nop\n' * 513,
    'a jump below 0': ' jmp -1', 'a jump to a register': ' jmp r0', 'a jump above 511': ' jmp 512', 'an unknown label': ' jmp nowhere',
    'a constant given twice': '.equ N 5\n.equ N 6\n mov r0, N', 'a label given twice': 'a: nop\na: nop', 'a constant without a value': '.equ N',
    'a pin name used for two pads': '.pin tx uo2\n.pin tx uo3\n pin tx=1', 'a pad that does not exist': '.pin a uo1', 'a misspelt directive': '.thred 0',
    'a thread given twice': '.thread 0\n nop\n.thread 0\n nop', 'thread 4': '.thread 4\n nop', 'a thread without instructions': ' nop\n.thread 1',
    'two words at one address': ' nop\n.org 0\n nop', 'a shift by 16': ' shl r0, 16', 'a shift by -1': ' shr r0, -1', 'division by zero': ' mov r0, 5 // 0',
    'a 9-bit fraction': ' cfg frac, 300', 'a checksum of 64 bits': ' cfg l0.width, 64', 'more delay than the buffer holds': ' cfg l0.lag, 48',
    'a 17-bit number': ' mov r0, 65536', 'three pin actions': ' pin uo2=1, uo3=1, uo4=1', 'two inputs': ' pin uio0=in(r0), uio1=in(r0)',
    'two registers in one pin instruction': ' pin uo2=out(r0), uo3=out(r1)', 'output on an input': ' pin ui3=1', 'input from an output': ' pin uo2=in(r0)',
    'a loop too far back': ' nop\n' * 8 + ' pin uo2=1, loop 0', 'a loop forwards': 'a: pin uo2=1, loop a + 1\n nop', 'an unknown wait': ' pin.x uo2=1',
    'an unknown instruction': ' mvo r0, 1', 'a missing operand': ' mov r0', 'an operand too many': ' mov r0, 1, 2', 'register 8': ' mov r8, 1',
}
MEANS = {   # text: (words, entries)
    '.thread 0\n.org 64 + 8\n halt': ({72: 0xF1000000}, {0: 72}),
    'l: nop\n nop\n pin uo2=1, loop l + 1': ({0: 0xF0000000, 1: 0xF0000000, 2: 8 << 22 | 2 << 19 | 1 << 5 | 1 << 2}, {0: 0}),
    '.equ A 3\n.equ B A * 2 + 1\n mov r1, B': ({0: 3 << 28 | 1 << 25 | 1 << 17 | 7}, {0: 0}),
    ' mov r0, -1': ({0: 3 << 28 | 1 << 17 | 0xFFFF}, {0: 0}),
    '.thread 1\n.org 4\n halt\n.thread 0\n.org 1\n nop': ({1: 0xF0000000, 4: 0xF1000000}, {0: 1, 1: 4}),
}


def main():
    count, bad = int(sys.argv[1]) if len(sys.argv) > 1 else 50000, 0
    kinds = [pin] * 5 + [alu] * 3 + [wait, jump, jump, memory, queue, config, config, misc]
    for _ in range(count // 500):
        prog = [R.choice(kinds)(pc) for pc in range(500)]
        for pc, ((text, want), got) in enumerate(zip(prog, assemble('\n'.join(t for t, _ in prog)).words)):
            if want != got:
                bad += 1
                print(f'"{text}" at {pc} gives {got:08x}, the tables say {want:08x}')
    print(f'{count // 500 * 500 - bad} of {count // 500 * 500} random instructions match the tables')
    for name, text in REJECTED.items():
        try:
            assemble(text)
        except AsmError:
            continue
        bad += 1
        print(f'accepted: {name}')
    for text, (want, entry) in MEANS.items():
        p = assemble(text)
        if p.entry != entry or any(w != want.get(a, 0x20000000) for a, w in enumerate(p.words)):
            bad += 1
            print(f'wrong meaning: {text!r}')
    print(f'{len(REJECTED)} faulty programs, {len(MEANS)} unusual ones: {"all as they should be" if not bad else "see above"}')
    sys.exit(bad != 0)


if __name__ == '__main__':
    main()
