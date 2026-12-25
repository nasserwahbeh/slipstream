#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""What sw/ssasm.py makes of many programs, as JSON for test.mjs: every .s file of the repository, random programs from the generator
of test/asm_fuzz.py, the programs that must be refused, and the repository's programs with one random change.
    web/cases.py [random programs] [changed programs]"""
import json
import pathlib
import random
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'sw'), str(ROOT / 'test')]
import asm_fuzz  # noqa: E402
from ssasm import AsmError, assemble  # noqa: E402

R = random.Random(11)
PIECES = ['0', '1', '7', '8', '9', '15', '16', '255', '256', '511', '512', '65535', '65536', '-1', '0x', '0x1F', '0b101', '0o17', '010', '1_000', '1__0',
          '1.5', '1a', ' ', '', ',', ':', '.', ';', '#', '=', '~', '+', '-', '*', '//', '/', '%', '<<', '>>', '|', '&', '^', '**', '(', ')', '[', ']',
          'r0', 'r7', 'r8', 'R1', 'z', 'msb', 'sh', 'phase', 'loop', 'loop 0', 'in(r0)', 'out(r1)', 'outn(r2)', 'uio0', 'uo2', 'uo1', 'ui3', 'ui2', 'tx',
          'True', 'None', 'if', 'or', 'break', 'pin', 'nop', '.t', '.e', '.x', 'pop', 'lput', 'cfg', 'get', 'l0.per', 'l1.lag', 'l2.per', 'frac', 'host',
          't3', 't4', '.equ', '.org', '.pin', '.thread', '.equ A 5', '\t', '\n', '\x1f', '\xa0', '\u00e9', '"', "'", '\\', '$', '!', '@', '{', 'constructor']


def result(text, defs=None):
    """The words and entry points, or the text of the refusal. A crash of the assembler counts as a refusal and is marked."""
    try:
        p = assemble(text, defs)
        return {'words': p.words, 'entry': p.entry}
    except AsmError as e:
        return {'error': str(e)}
    except Exception as e:                                             # not a refusal but a bug
        return {'error': None, 'crash': f'{type(e).__name__}: {e}'[:200]}


def change(text):
    """One random change: (start, end, what comes in its place)"""
    tokens = [m.span() for m in re.finditer(r'\w+|[^\w\s]+', '\n'.join(s.split(';')[0].ljust(len(s)) for s in text.split('\n')))]
    start, end = R.choice(tokens)
    kind = R.randrange(6)
    if kind == 0:                                                      # one piece for another
        return start, end, R.choice(PIECES)
    if kind == 1:                                                      # something added
        return start, start, R.choice(PIECES) + R.choice(['', ' '])
    if kind == 2:                                                      # something from elsewhere in the program
        a, b = R.choice(tokens)
        return start, end, text[a:b]
    if kind == 3:                                                      # one character lost
        at = R.randrange(start, end)
        return at, at + 1, ''
    at = text.rfind('\n', 0, start) + 1                                # a whole line lost, or twice
    stop = text.find('\n', start) + 1 or len(text)
    return at, stop, '' if kind == 4 else text[at:stop] * 2


def main():
    count, changes = (int(x) for x in (sys.argv[1:] + ['3000', '20000'][len(sys.argv) - 1:]))
    files = {str(p.relative_to(ROOT).as_posix()): p.read_text(encoding='utf8') for p in sorted(ROOT.rglob('*.s')) if '.git' not in p.parts}
    out = {'files': [{'name': n, 'text': t, **result(t)} for n, t in files.items()], 'random': [], 'refused': [], 'changed': []}
    price = {f'V{i}': ord(c) for i, c in enumerate('0099')}
    out['files'].append({'name': 'eth_rewrite.s with values from outside', 'text': files['firmware/eth_rewrite.s'], 'defs': price,
                         **result(files['firmware/eth_rewrite.s'], price)})
    f = asm_fuzz
    kinds = [f.pin] * 5 + [f.alu] * 3 + [f.wait, f.jump, f.jump, f.memory, f.queue, f.config, f.config, f.misc]
    for _ in range(count):
        text = '\n'.join(f.R.choice(kinds)(pc)[0] for pc in range(f.R.randrange(1, 80)))
        out['random'].append({'text': text, **result(text)})
    out['refused'] = [{'name': n, 'text': t, **result(t)} for n, t in f.REJECTED.items()]
    out['refused'] += [{'name': t, 'text': t, **result(t)} for t in f.MEANS]
    for _ in range(changes):
        name = R.choice(list(files))
        start, end, new = change(files[name])
        out['changed'].append({'name': name, 'start': start, 'end': end, 'new': new, **result(files[name][:start] + new + files[name][end:])})
    json.dump(out, sys.stdout)


if __name__ == '__main__':
    main()
