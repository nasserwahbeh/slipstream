"""The eight protocols drawn after the RTL was frozen (heldout/DRAW.txt). Decoders are written from the protocol
descriptions and share nothing with the firmware. NEC and RC5 run with time compressed 8 times to keep simulation short."""
import random
import cocotb
from bench import *
from test_proto import uart_decode, uart_wave
HO = os.path.join(H, '..', 'heldout')
src = lambda n: '\n' + pathlib.Path(HO, n + '.s').read_text()
US = 1000 / TCK
runs = lambda s: [(s[i], j - i) for i, j in zip(*(lambda e: (e, e[1:]))([0] + [k for k in range(1, len(s)) if s[k] != s[k - 1]] + [len(s)]))]

@cocotb.test()
async def dht22(dut):
    b = Bench(dut); b.ext[0] = None; await b.up(); await b.load(src('dht22'))
    for h, t in ((652, 0x8065), (31, 250)):
        raw = h.to_bytes(2, 'big') + t.to_bytes(2, 'big'); raw += bytes([sum(raw) & 255]); st = {'low': 0}
        def dev(b):
            if 'q' in st:
                while st['q'] and b.n >= st['q'][0][0]: b.ext[0] = st['q'].pop(0)[1]
            elif b.pads & 1 == 0: st['low'] += 1
            elif st['low']:
                assert st['low'] >= 1000 * US * .98, 'start pulse too short'
                T, q = b.n + 30 * US, []
                for lv, us in [(0, 80), (None, 80)] + [x for c in raw for i in range(8) for x in ((0, 50), (None, 70 if c >> 7 - i & 1 else 27))] + [(0, 50), (None, 1)]: q.append((T, lv)); T += us * US
                st['q'] = q
        b.dev = [dev]; await b.push(0, 1); assert await b.pop(3, 900) == [h, t, raw[4] << 8]; await b.clk(4000)
    b.dev = []; b.ext[0] = None; await b.push(0, 1); assert await b.pop(1) == [0xFFFF]

@cocotb.test()
async def hd44780(dut):
    b = Bench(dut); await b.up(); got, st = [], dict(e=0, t=0, d=0, nib=[])
    def lcd(b):
        e, d = b.uo >> 3 & 1, (b.pads >> 4, b.uo >> 2 & 1)
        if d != st.get('v'): assert not st['e'], 'bus moved while E is high'; st['v'] = d; st['d'] = b.n
        if e and not st['e']: assert (b.n - st['d']) * TCK >= 80 and (b.n - st['t']) * TCK >= 500; st['t'] = b.n
        if st['e'] and not e:
            assert (b.n - st['t']) * TCK >= 450; st['nib'].append(d)
            if len(st['nib']) == 2: got.append((d[1], st['nib'][0][0] << 4 | d[0], b.n)); st['nib'] = []
        st['e'] = e
    await b.load(src('hd44780')); await b.clk(50); b.dev = [lcd]; t = [0x028, 0x201, 0x148, 0x169]; await b.push(0, *t)
    await b.until(lambda: len(got) == 4, 300000); assert [r << 8 | v for r, v, _ in got] == [x & 0x1FF for x in t]
    d = [(y[2] - x[2]) / US for x, y in zip(got, got[1:])]; assert d[0] >= 37 and d[1] >= 1520 and d[2] >= 37, d

@cocotb.test()
async def lin(dut):
    b = Bench(dut); b.ext[8] = 1; await b.up(); await b.load(src('lin')); bit = 1e9 / 19200 / TCK
    for ident, data, bad in ((0x23, b'\x12\xff\x80', 0), (0x3C, b'\x01', 1)):
        p = ident | (bin(ident & 0b010111).count('1') & 1) << 6 | (1 ^ bin(ident & 0b111010).count('1') & 1) << 7
        b.rec = []; await b.push(0, len(data) << 8 | ident); await b.clk(int(bit * 41))
        s = [x >> 8 & 1 for x in b.rec]; r = runs(s); brk = next(i for i, (v, n) in enumerate(r) if not v and n > 12.5 * bit)
        assert r[brk][1] >= 13 * bit * .999 and r[brk + 1][1] >= bit * .99
        at = sum(n for _, n in r[:brk + 1]); assert uart_decode(s[at:], bit=bit)[:2] == [(0x55, True, True), (p, True, True)], hex(p)
        c = p
        for x in data: c += x; c -= 255 * (c > 255)
        w, _ = uart_wave(8, data + bytes([(255 - c) ^ bad]), b.n * TCK + 50000, bit=1e9 / 19200 * 1.01); b.dev = [w]
        assert await b.pop(len(data) + 1, 900) == list(data) + [1 - bad]; await b.clk(2000)

@cocotb.test()
async def midi(dut):
    b = Bench(dut); b.ext[8] = 1; await b.up(); await b.load('uart', P=1920, F=0, run=1); b.rec = []; m = [0x90, 60, 100, 0x80]
    await b.push(0, *m); await b.clk(1920 * 42); assert uart_decode([x >> 8 & 1 for x in b.rec], bit=1920) == [(c, True, True) for c in m]

def envelope(s, half):
    """Carrier bursts and gaps in units of the half period; checks the carrier itself."""
    r = runs(s); out = []
    for v, n in r:
        if n < 1.5 * half:
            assert .9 * half < n, 'carrier'
            if out and out[-1][0]: out[-1][1] += 1
            else: out.append([1, 1])
        else: out.append([0, n / half])
    return out

@cocotb.test()
async def nec(dut):
    b = Bench(dut); await b.up(); k = 8; hp = 60e6 / 38000 / 2 / k; await b.load(src('nec'), H=int(hp), F=int(hp % 1 * 256)); b.rec = []
    await b.push(0, 0x5A0C); await b.clk(int(69e-3 * 60e6 / k)); e = envelope([x >> 8 & 1 for x in b.rec], hp); us = 1e6 / 76000
    i = next(j for j, x in enumerate(e) if x[0]); e = [(v, n * us) for v, n in e[i:]]; near = lambda a, t: abs(a - t) < .08 * t
    assert near(e[0][1], 9000) and near(e[1][1], 4500), e[:3]; bits = []
    for (m, a), (_, g) in zip(e[2:66:2], e[3:67:2]): assert m and near(a, 562.5), a; bits.append(int(g > 1100)); assert near(g, 1687.5 if g > 1100 else 562.5), g
    assert to_bytes(bits) == bytes([0x5A, 0xA5, 0x0C, 0xF3])

@cocotb.test()
async def rc5(dut):
    b = Bench(dut); await b.up(); k = 8; hp = 60e6 / 36000 / 2 / k; await b.load(src('rc5'), H=int(hp), F=int(hp % 1 * 256)); b.rec = []; f = 0b11_0_00101_110101
    await b.push(0, f); await b.clk(int(26e-3 * 60e6 / k)); s = [x >> 8 & 1 for x in b.rec]; first = s.index(1); t0 = first - 64 * hp     # first bit is 1: space then mark
    on = [sum(s[int(t0 + (64 * j + 8) * hp):int(t0 + (64 * j + 56) * hp)]) > 5 * hp for j in range(28)]; envelope(s, hp)
    assert all(on[2 * i] != on[2 * i + 1] for i in range(14)) and sum(int(on[2 * i + 1]) << 13 - i for i in range(14)) == f

@cocotb.test()
async def ps2(dut):
    b = Bench(dut); b.ext.update({0: None, 1: None}); await b.up(); await b.load(src('ps2_device')); st = dict(p=3, b=[], t=0); got = []
    def host(b):
        c, pc = b.pads >> 1 & 1, st['p'] >> 1 & 1
        if b.ext[1] is None:
            if pc and not c: st['b'].append(b.pads & 1); st['f'] = b.n
            if c and not pc and 'f' in st: assert 30 <= (b.n - st['f']) / US <= 50
            if not c and not pc: assert (b.pads ^ st['p']) & 1 == 0, 'data moved while the clock is low'
            if len(st['b']) == 11: x = st['b']; st['b'] = []; got.append((to_bytes(x[1:9])[0], x[0] == 0 and x[10] == 1 and sum(x[1:10]) % 2 == 1))
        st['p'] = b.pads
    await b.clk(100); b.dev = [host]; await b.push(0, 0x1C, 0xF0); await b.until(lambda: len(got) == 1, 90000, 'first byte')
    await b.until(lambda: len(st['b']) == 4, 90000); await b.until(lambda: b.pads >> 1 & 1, 9000); await b.clk(300)
    b.ext[1] = 0; await b.clk(6000); st['b'] = []; b.ext[1] = None; st.pop('f')                      # the host inhibits mid-byte
    await b.until(lambda: len(got) == 2, 120000, 'repeat'); assert got == [(0x1C, True), (0xF0, True)]

@cocotb.test()
async def wiegand(dut):
    b = Bench(dut); b.ext.update({8: 1, 9: 1}); await b.up(); await b.load(src('wiegand26'))
    for fac, card, flip in ((0xA5, 0xC3D2, 0), (1, 2, 1)):
        m = [fac >> 7 - i & 1 for i in range(8)] + [card >> 15 - i & 1 for i in range(16)]; x = [sum(m[:12]) % 2] + m + [1 - sum(m[12:]) % 2]; x[25] ^= flip
        for v in x: b.ext[8 + v] = 0; await b.clk(int(50 * US)); b.ext[8 + v] = 1; await b.clk(int(150 * US))
        assert await b.pop(3) == [fac, card, 1 - flip]
