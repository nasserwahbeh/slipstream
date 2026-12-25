#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Slipstream assembler. Usage: ssasm.py prog.s [-o prog.hex] [-l]"""
import ast, operator, re, sys
from dataclasses import dataclass, field

ALU = dict(mov=0, add=1, sub=2, **{'and': 3, 'or': 4}, xor=5, shl=6, shr=7, cmp=8, crc=9, rcl=10, rcr=11, swap=12, tst=13, adc=14, rev=15)
JMP = dict(jmp=0, jz=1, jnz=2, jc=3, jnc=4, djnz=7, jq=8, joq=9, jrx0=10, jrx1=11, jact0=12, jact1=13, jtx0=14, jtx1=15, jge=3, jlt=4)
MISC = dict(nop=0, halt=1, trst=2, irq=3, lc=4, clr=5)
LREG = dict(mode=0, pins=1, per=2, pfrac=3, gap=4, sof=5, lag=6, polyl=7, polyh=8, width=9, epos=10, edat=11, fpos=12, cmd=13)
LGET = dict(stat=0, ipos=1, opos=2, rl=3, rh=4, sl=5, sh=6)
CFG = dict(period=0, frac=1, phase=2, evt=3, od=4)
LIMIT = dict(frac=255, pfrac=255, evt=127, od=255, lag=47, width=32, pins=0x3FFF, fpos=0x3FFF, cmd=15)   # field sizes, SPEC sections 4 and 5
GET = dict(now=0, flags=1, etime=2, pins=3, tid=4)
NEEDS = {'.equ': 'a name and a value', '.pin': 'a name and a pad', '.thread': 'a number'}
ILL = 2 << 28                            # fills unused words: a thread that runs off its end stops and sets ILL
for n in (0, 1):
    CFG.update({f'l{n}.{k}': 16 * (n + 1) + v for k, v in LREG.items()})
    GET.update({f'l{n}.{k}': 16 * (n + 1) + v for k, v in LGET.items()})
OUT = {**{f'uio{i}': i for i in range(8)}, **{f'uo{i}': i + 6 for i in range(2, 8)}}
IN = {**{f'uio{i}': i for i in range(8)}, **{f'ui{i}': i + 5 for i in range(3, 8)}}


class AsmError(Exception):
    pass


@dataclass
class Program:
    words: list = field(default_factory=list)
    entry: dict = field(default_factory=dict)
    labels: dict = field(default_factory=dict)
    listing: list = field(default_factory=list)


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.FloorDiv: operator.floordiv,
        ast.LShift: operator.lshift, ast.RShift: operator.rshift, ast.BitOr: operator.or_, ast.BitAnd: operator.and_,
        ast.BitXor: operator.xor, ast.Mod: operator.mod}


def evaluate(text, names):
    def go(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, int):
            return n.value
        if isinstance(n, ast.Name):
            if n.id in names:
                return names[n.id]
            raise AsmError(f'unknown name "{n.id}"')
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](go(n.left), go(n.right))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.Invert)):
            v = go(n.operand)
            return -v if isinstance(n.op, ast.USub) else ~v
        raise AsmError(f'cannot evaluate "{text}"')
    try:
        return go(ast.parse(text.strip(), mode='eval').body)
    except (SyntaxError, ValueError, ZeroDivisionError):
        raise AsmError(f'cannot parse "{text}"') from None


def assemble(src, defs=None):
    names, pins, lines, entry, pc = dict(defs or {}), {}, [], {}, 0
    labels, equs = {}, set()
    for no, raw in enumerate(src.splitlines(), 1):
        s = raw.split(';')[0].strip()
        try:
            while (m := re.match(r'^([A-Za-z_]\w*):\s*', s)):
                if m[1] in labels or m[1] in names:
                    raise AsmError(f'"{m[1]}" defined twice')
                labels[m[1]] = pc
                s = s[m.end():]
            if not s:
                continue
            if s.startswith('.'):
                w = s.split(None, 2)
                if w[0] == '.equ':
                    if w[1] in equs or w[1] in labels: raise AsmError(f'"{w[1]}" defined twice')
                    equs.add(w[1]); names.setdefault(w[1], evaluate(w[2], names))      # command-line values win
                elif w[0] == '.pin':
                    if w[2] not in IN and w[2] not in OUT:
                        raise AsmError(f'no pad "{w[2]}"')
                    if pins.get(w[1], w[2]) != w[2]: raise AsmError(f'pin "{w[1]}" is already {pins[w[1]]}: names are shared by all threads in the file')
                    pins[w[1]] = w[2]
                elif w[0] == '.thread':
                    t = int(w[1])
                    if not 0 <= t < 4 or t in entry:
                        raise AsmError('bad or repeated thread')
                    entry[t] = None                                   # the next instruction, after any .org
                elif w[0] == '.org':
                    pc = evaluate(' '.join(w[1:]), names)
                    if not 0 <= pc < 512: raise AsmError(f'address {pc} is outside 0 to 511')
                else:
                    raise AsmError(f'unknown directive {w[0]}')
                continue
        except (AsmError, IndexError, ValueError) as e:
            raise AsmError(f'line {no}: {e if isinstance(e, AsmError) else f"{w[0]} needs {NEEDS[w[0]]}"}') from None
        lines.append((no, pc, s, raw))
        entry = {t: pc if e is None else e for t, e in entry.items()}
        pc += 1
        if pc > 512:
            raise AsmError(f'line {no}: program longer than 512 words')
    env = {**names, **labels}
    for p, pad in pins.items():
        env.setdefault(p, IN.get(pad, OUT.get(pad)))
    if None in entry.values():
        raise AsmError('a thread has no instructions')
    if len({l[1] for l in lines}) != len(lines):
        raise AsmError('two instructions share an address')
    prog = Program([ILL] * (max((l[1] for l in lines), default=-1) + 1), entry or {0: 0}, labels)
    for no, pc, s, raw in lines:
        try:
            w = _encode(s, pc, env, pins, labels)
        except (AsmError, ValueError, KeyError, IndexError) as e:
            raise AsmError(f'line {no}: {e if isinstance(e, AsmError) else "bad operands: " + s}') from None
        prog.words[pc] = w
        prog.listing.append(f'{pc:03x} {w:08x}  {raw.rstrip()}')
    return prog


def _encode(s, pc, env, pins, labels):
    m = re.match(r'^([\w]+)(?:\.([ten]))?\s*(.*)$', s)
    if not m:
        raise AsmError('cannot parse')
    op, sync, rest = m[1].lower(), m[2], m[3]
    a = [x.strip() for x in rest.split(',')] if rest else []

    def reg(x):
        r = re.fullmatch(r'r([0-7])', x)
        if not r:
            raise AsmError(f'"{x}" is not a register')
        return int(r[1])

    def isreg(x):
        return re.fullmatch(r'r[0-7]', x) is not None

    def imm(x, bits=16):
        v = evaluate(x, env)
        if not -(1 << (bits - 1)) <= v < (1 << bits):
            raise AsmError(f'{v} does not fit in {bits} bits')
        return v & ((1 << bits) - 1)

    def target(x):
        v = evaluate(x, env)
        if not 0 <= v < 512:
            raise AsmError(f'address {v} is outside 0 to 511')
        return v

    def pad(x, table, what):
        x = pins.get(x, x)
        if x not in table:
            raise AsmError(f'"{x}" is not an {what} pin')
        return table[x]

    def count(*n):
        if len(a) not in n:
            raise AsmError(f'{op} takes {" or ".join(map(str, n))} operands')

    if sync and op not in ('pin', 'nop'):
        raise AsmError(f'only pin and nop can wait for .{sync}')
    if op == 'pin' or (op == 'nop' and (sync or a)):
        w = {None: 0, 't': 1, 'e': 2, 'n': 3}[sync] << 26
        acts, r, msb, sh = [], None, 0, 0
        for x in a:
            if x == 'msb': msb = 1
            elif x == 'sh': sh = 1
            elif x == 'phase': w |= 1 << 6
            elif x.startswith('loop'):
                t = x.split(None, 1)[1]
                off = pc - (labels[t] if t in labels else evaluate(t, env))
                if not 0 <= off <= 7:
                    raise AsmError('loop target must be 0 to 7 words back')
                w |= 1 << 5 | off << 2
            else:
                p, v = [y.strip() for y in x.split('=', 1)]
                k = {'0': 1, '1': 2, '~': 3, 'z': 7}.get(v)
                if k is None:
                    q = re.fullmatch(r'(outn?|in)\((r[0-7])\)', v)
                    if not q:
                        lv = evaluate(v, env)                 # a level given by an expression
                        if lv not in (0, 1):
                            raise AsmError(f'bad pin action "{v}"')
                        acts.append((pad(p, OUT, 'output'), 1 + lv))
                        continue
                    k = {'out': 4, 'outn': 5, 'in': 6}[q[1]]
                    if r is not None and r != reg(q[2]):
                        raise AsmError('one register per pin instruction')
                    r = reg(q[2])
                acts.append((pad(p, IN if k == 6 else OUT, 'input' if k == 6 else 'output'), k))
        if len(acts) > 2:
            raise AsmError('at most two pin actions')
        if sum(k == 6 for _, k in acts) > 1:
            raise AsmError('at most one input per instruction')
        for (p, k), sft in zip(acts, (19, 12)):
            w |= p << (sft + 3) | k << sft
        return w | (r or 0) << 9 | msb << 8 | sh << 7
    if op == 'wait':
        count(2, 3)
        return 1 << 28 | pad(a[0], IN, 'input') << 22 | (imm(a[1], 1) << 21) | (1 << 20 | imm(a[2]) if len(a) == 3 else 0)
    if op in ALU:
        if op in ('rcl', 'rcr'):
            count(1); a = a + ['0']
        if op in ('swap', 'rev') and len(a) == 1:
            a = a * 2
        count(2)
        w = 3 << 28 | reg(a[0]) << 25 | ALU[op] << 18
        if op in ('shl', 'shr') and not isreg(a[1]) and not 0 <= evaluate(a[1], env) < 16:
            raise AsmError('shift by 0 to 15 only')
        return w | (reg(a[1]) << 22 if isreg(a[1]) else 1 << 17 | imm(a[1]))
    if op in JMP:
        count(1)
        return 4 << 28 | JMP[op] << 24 | target(a[0])
    if op in ('jhi', 'jlo'):
        count(2)
        return 4 << 28 | (5 if op == 'jhi' else 6) << 24 | pad(a[0], IN, 'input') << 16 | target(a[1])
    if op == 'jal':
        count(2); return 5 << 28 | reg(a[0]) << 25 | target(a[1])
    if op == 'jr':
        count(1); return 6 << 28 | reg(a[0]) << 22
    if op in ('ld', 'st'):
        count(2)
        mem, r = (a[1], a[0]) if op == 'ld' else (a[0], a[1])
        q = re.fullmatch(r'\[\s*(r[0-7])\s*(?:\+\s*(.+))?\]', mem)
        if not q:
            raise AsmError('address must look like [r1+4]')
        return (7 if op == 'ld' else 8) << 28 | reg(r) << 25 | reg(q[1]) << 22 | imm(q[2] or '0', 10)
    if op == 'push':
        count(2); return 9 << 28 | reg(a[1]) << 22 | {'t0': 0, 't1': 1, 't2': 2, 't3': 3, 'host': 4}[a[0]] << 19
    if op == 'pop':
        count(1); return 10 << 28 | reg(a[0]) << 25
    if op == 'lput':
        count(2); return 11 << 28 | reg(a[1]) << 22 | imm(a[0], 1) << 21
    if op == 'lget':
        count(2); return 12 << 28 | reg(a[0]) << 25 | imm(a[1], 1) << 21
    if op == 'cfg':
        count(2)
        top = LIMIT.get(a[0].split('.')[-1])
        if top and not isreg(a[1]) and not 0 <= evaluate(a[1], env) <= top:
            raise AsmError(f'{a[0]} takes 0 to {top}')
        return 13 << 28 | CFG[a[0]] << 22 | (reg(a[1]) << 19 if isreg(a[1]) else 1 << 17 | imm(a[1]))
    if op == 'get':
        count(2); return 14 << 28 | reg(a[0]) << 25 | GET[a[1]] << 19
    if op in MISC:
        w = 15 << 28 | MISC[op] << 24
        if op == 'lc':
            count(1)
            return w | (reg(a[0]) << 19 if isreg(a[0]) else 1 << 17 | imm(a[0], 8))
        count(0)
        return w
    raise AsmError(f'unknown instruction "{op}"')


def main():
    import argparse
    p = argparse.ArgumentParser(); p.add_argument('src'); p.add_argument('-o'); p.add_argument('-l', action='store_true')
    a = p.parse_args()
    try:
        prog = assemble(open(a.src, encoding='utf8').read())
    except AsmError as e:
        sys.exit(f'{a.src}: {e}')
    if a.l: print('\n'.join(prog.listing))
    print(f'{len(prog.words)} words, entries {prog.entry}')
    if a.o: open(a.o, 'w').write('\n'.join(f'{w:08x}' for w in prog.words) + '\n')


if __name__ == '__main__':
    main()
