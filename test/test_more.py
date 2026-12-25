import random
import cocotb
from bench import *
from test_proto import crc16 as modbus_crc
pack = lambda bits: [sum(b << 15 - i for i, b in enumerate(bits[k:k + 16])) for k in range(0, len(bits), 16)]

def crc_usb16(data):
    c = 0xFFFF
    for x in data:
        c ^= x
        for _ in range(8): c = c >> 1 ^ (0xA001 if c & 1 else 0)
    return (c ^ 0xFFFF).to_bytes(2, 'little')
def crc5(v, n=11):
    c = 0x1F
    for i in range(n):
        f = (c & 1) ^ (v >> i & 1); c >>= 1; c ^= 0x14 if f else 0
    return c ^ 0x1F

class UsbPeer:
    """Independent low-speed peer: samples D+/D- in the middle of each bit by time, undoes NRZI and stuffing, and can answer."""
    def __init__(s, reply=None, ppm=0): s.s, s.pk, s.reply, s.tx, s.ppm = [], [], reply, [], ppm
    def __call__(s, b):
        p = b.pads & 3
        if s.tx:
            t = (b.n - s.t0) * TCK; k = int(t // (2000 / 3 * (1 + s.ppm * 1e-6)))
            v = s.tx[k] if k < len(s.tx) else None
            if k >= len(s.tx): s.tx = []; b.ext[0] = b.ext[1] = None
            if v is not None and k >= 0: b.ext[0], b.ext[1] = v
            return
        s.s.append(p)
        if len(s.s) > 100 and s.s[-70:-30] == [0] * 40 and s.s[-1] == 2:
            s.pk.append(s.dec(s.s)); s.s = []
            if s.reply: s.tx = s.enc(s.reply); s.t0 = b.n + 100; s.reply = None
    def dec(s, w):
        i = next(k for k in range(len(w)) if w[k] == 1); r, n, prev, out = [], 0, 2, []
        while True:
            v = w[int(i + 20)]
            if v == 0: break
            x = int(v == prev)
            if n == 6: assert x == 0, 'stuffing'; n = 0
            else: out.append(x); n = n + 1 if x else 0
            prev = v; j = next((k for k in range(int(i + 30), int(i + 50)) if w[k] != w[k - 1]), None); i = j if j else i + 40
        assert out[:8] == [0] * 7 + [1]; return to_bytes(out[8:])
    def enc(s, data):
        lv, n, o = 1, 0, []                       # level 1 = J
        for x in [0] * 7 + [1] + bits_lsb(data):
            if x: n += 1
            else: lv ^= 1; n = 0
            o.append(lv)
            if n == 6: lv ^= 1; n = 0; o.append(lv)
        return [(0, 1) if l else (1, 0) for l in o] + [(0, 0)] * 2 + [(0, 1)]

@cocotb.test()
async def usb_ls(dut):
    b = Bench(dut); b.pull = 0xFE; b.ext.update({0: None, 1: None}); await b.up(); await b.load('usb_ls')
    async def send(d, want):
        x = bits_lsb(d); await b.wr(1, 0, pack(x)); await b.push(0, len(x) | want << 15)
    setup = bytes([0x2D, 0, 0x10]); assert crc5(0) == 2                 # SETUP addr 0 endp 0 is 2D 00 10
    d0 = bytes([0xC3]) + bytes([0x80, 6, 0, 1, 0, 0, 0x40, 0]); d0 += crc_usb16(d0[1:])
    for ppm in (0, 15000, -15000):                                     # devices may be off by 1.5 %
        ones = bytes([0x4B]) + b'\xff\xff\xff\x00\x7e\xfc\x12\x01'; ones += crc_usb16(ones[1:])
        p = UsbPeer(ppm=ppm); b.dev = [p]; await send(setup, 0); await b.until(lambda: p.pk, 8000, 'SETUP'); await b.clk(100)
        p.reply = ones; await send(d0, 1); n, r = await b.pop(2)
        assert p.pk == [setup, d0], p.pk
        w = await b.rd(1, 512, (n + 15) // 16); got = to_bytes([x >> 15 - i & 1 for x in w for i in range(16)][8:n])
        assert got == ones and r == 0x800D, (ppm, n, got.hex(), hex(r))
    p.reply = None; p.s = []; await send(setup, 1); assert await b.pop(1) == [0xFFFF]

class CanNode:
    """Independent receiver on the bus. Hard-syncs on SOF, checks stuffing, form and CRC, drives ACK."""
    def __init__(s, ack=1, jam=None): s.ack, s.jam, s.st, s.out, s.drv = ack, jam, None, None, 1
    def __call__(s, b):
        tx = b.uo >> 2 & 1; bus = tx & s.drv; b.ext[8] = bus; s.drv = 1
        if s.st is None:
            if getattr(s, 'p', 1) and not bus: s.st = dict(t=b.n, raw=[], k=0)
            s.p = bus; return
        t, k = s.st['t'], s.st['k']; x = (b.n - t) / 120
        if s.jam is not None and s.jam <= x < s.jam + 1: s.drv = 0
        if s.st.get('ackat') is not None and s.ack and s.st['ackat'] <= x < s.st['ackat'] + 1: s.drv = 0
        if x >= k + .7: s.st['raw'].append(bus); s.st['k'] += 1; s.parse()
        if s.st['k'] > 12 and s.st['raw'][-11:] == [1] * 11: s.st = None; s.p = 1
    def parse(s):
        r, o, n, l, i = s.st['raw'], [], 0, None, 0
        need = None
        while i < len(r):
            if n == 5:
                if r[i] == l: s.out = 'stuff error'; return
                l, n = r[i], 1; i += 1
                if need is not None and len(o) == need: break
                continue
            if need is not None and len(o) == need: break
            o.append(r[i]); n = n + 1 if r[i] == l else 1; l = r[i]; i += 1
            if len(o) == 19: need = 19 + 8 * int(''.join(map(str, o[15:19])), 2) + 15
        if need and len(o) == need and n != 5 and s.st.get('ackat') is None and i <= len(r):
            c = 0
            for x in o[:-15]: f = c >> 14 ^ x; c = c << 1 & 0x7FFF ^ (0x4599 if f else 0)
            ok = c == int(''.join(map(str, o[-15:])), 2); s.out = (int(''.join(map(str, o[1:12])), 2), bytes(int(''.join(map(str, o[19 + 8 * j:27 + 8 * j])), 2) for j in range((need - 34) // 8)), ok)
            s.st['ackat'] = i + 1 if ok else None

def can_bits(ident, data): return [0] + [ident >> 10 - i & 1 for i in range(11)] + [0, 0, 0] + [len(data) >> 3 - i & 1 for i in range(4)] + [x >> 7 - i & 1 for x in data for i in range(8)]

@cocotb.test()
async def can(dut):
    b = Bench(dut); b.ext[8] = 1; await b.up(); await b.load('can_tx'); R = random.Random(8)
    for ident, data in ((0x123, b'\x00\x00\x00\xff\xff\xff\xff'), (0x555, b''), (0x7F0, bytes(R.randrange(256) for _ in range(8)))):
        c = CanNode(); b.dev = [c]; x = can_bits(ident, data); await b.wr(1, 0, pack(x)); await b.push(0, len(x))
        r = await b.pop(1); assert r == [0] and c.out == (ident, data, True), (r, c.out, c.st, len(x))
    c = CanNode(ack=0); b.dev = [c]; await b.push(0, len(x)); assert await b.pop(1) == [1]
    await b.clk(1500); c = CanNode(jam=3); b.dev = [c]; await b.push(0, len(x)); assert await b.pop(1) == [2]     # another node wins
    await b.clk(400); assert b.uo >> 2 & 1

class Tap:
    """IEEE 1149.1 state machine with a 32-bit IDCODE register."""
    N = dict(tlr=('rti', 'tlr'), rti=('rti', 'sdr'), sdr=('cdr', 'sir'), cdr=('shdr', 'e1d'), shdr=('shdr', 'e1d'), e1d=('pd', 'ud'), pd=('pd', 'e2d'), e2d=('shdr', 'ud'), ud=('rti', 'sdr'), sir=('cir', 'tlr'), cir=('shir', 'e1i'), shir=('shir', 'e1i'), e1i=('pi', 'ui'), pi=('pi', 'e2i'), e2i=('shir', 'ui'), ui=('rti', 'sdr'))
    def __init__(s, idc): s.id, s.st, s.p, s.sr, s.tdi = idc, 'pd', 0, 0, []
    def __call__(s, b):
        c, tms, tdi = b.uo >> 2 & 1, b.uo >> 3 & 1, b.uo >> 4 & 1
        if c and not s.p:
            if s.st == 'cdr': s.sr = s.id
            if s.st == 'shdr': s.tdi.append(tdi); s.sr = s.sr >> 1 | tdi << 31
            s.st = s.N[s.st][tms]
        if s.p and not c: b.ext[8] = s.sr & 1
        s.p = c

@cocotb.test()
async def jtag(dut):
    b = Bench(dut); b.ext[8] = 0; await b.up(); await b.load('jtag'); t = Tap(0x4BA00477); b.dev = [t]
    tms = [1] * 5 + [0, 1, 0, 0] + [0] * 31 + [1, 1, 0] + [0] * 5; tdi = [0] * 9 + [i & 1 for i in range(32)] + [0] * 7
    w = lambda v: [sum(x << i for i, x in enumerate(v[k:k + 16])) for k in range(0, 48, 16)]
    for m, d in zip(w(tms), w(tdi)): await b.push(0, m, d)
    r = await b.pop(3); bits = [x >> i & 1 for x in r for i in range(16)]
    assert sum(x << i for i, x in enumerate(bits[9:41])) == 0x4BA00477, [hex(x) for x in r]
    assert t.st == 'rti' and t.tdi == [i & 1 for i in range(32)]

class SwdTarget:
    def __init__(s, val, ack=1): s.v, s.a, s.p, s.h, s.ones, s.st, s.n = val, ack, 0, [], 0, 'off', 0
    def __call__(s, b):
        c, d = b.uo >> 2 & 1, b.pads & 1
        if c and not s.p:
            s.ones = s.ones + 1 if d else 0
            if s.ones >= 50: s.st = 'idle'; s.h = []
            elif s.st == 'idle' and (d or s.h):
                s.h.append(d)
                if len(s.h) == 8:
                    r = s.h; assert r[0] and r[7] and not r[6] and r[5] == sum(r[1:5]) % 2, r
                    s.st, s.n = 'reply', 0; s.q = [None] + [s.a >> i & 1 for i in range(3)] + ([s.v >> i & 1 for i in range(32)] + [bin(s.v).count('1') & 1] if s.a == 1 else [])
            elif s.st == 'reply':
                s.n += 1
                if s.n >= len(s.q): s.st, s.h = 'turn', []; b.ext[0] = None
                else: b.ext[0] = s.q[s.n]
            elif s.st == 'turn': s.st = 'idle'
        s.p = c

@cocotb.test()
async def swd(dut):
    b = Bench(dut); b.ext[0] = None; await b.up(); t = SwdTarget(0x2BA01477); b.dev = [t]; await b.load('swd')
    await b.push(0, 0xA5); assert await b.pop(4) == [1, 0x1477, 0x2BA0, bin(0x2BA01477).count('1') & 1]     # DPIDR read
    t.a = 2; await b.push(0, 0xA5); assert await b.pop(1) == [2]                                            # WAIT
    t.a = 1; await b.push(0, 0xA5); assert (await b.pop(4))[:3] == [1, 0x1477, 0x2BA0]
    assert b.fight == 0, 'both ends drove the data line'

class OneWire:
    """DS18B20-like slave: reset and presence, bytes by slot timing, replies with a ROM code to command 0x33."""
    def __init__(s, rom): s.rom, s.p, s.t, s.rx, s.tx, s.low = rom, 1, 0, [], [], []
    def __call__(s, b):
        d = b.pads & 1; us = (b.n - s.t) * TCK / 1000; drv = None
        if s.p and not d and not (s.low and b.n < s.low[1]): s.fall = b.n
        if not s.p and d and hasattr(s, 'fall') and not (s.low and b.n <= s.low[1] + 1):
            w = (b.n - s.fall) * TCK / 1000
            if w > 470: s.low = [b.n + 1800, b.n + 1800 + 7200]; s.rx = []; s.tx = []
            elif not s.tx and not s.sent: s.rx.append(int(w < 15)); assert w < 15 or 60 <= w < 120, w
            if len(s.rx) == 8 and to_bytes(s.rx) == b'\x33': s.tx = bits_lsb(s.rom); s.rx = []
        if s.p and not d and s.tx and s.fall == b.n:
            s.sent = True
            if s.tx.pop(0) == 0: s.low = [b.n, b.n + 1800]
        elif d: s.sent = False
        if s.low and s.low[0] <= b.n < s.low[1]: drv = 0
        b.ext[0] = drv; s.p = d
    sent = False

@cocotb.test()
async def onewire(dut):
    b = Bench(dut); b.ext[0] = None; await b.up(); rom = b'\x28\xff\x00\xa5\x11'; s = OneWire(rom); b.dev = [s]; await b.load('onewire')
    await b.push(0, 0x200); assert await b.pop(1) == [0], 'no presence'
    await b.push(0, 0x33); assert await b.pop(1) == [0x33]
    await b.push(0, 0xFF, 0xFF, 0xFF); assert bytes(await b.pop(3)) == rom[:3]
    b.dev = []; b.ext[0] = None; await b.push(0, 0x200); assert await b.pop(1) == [1]

@cocotb.test()
async def ws2812(dut):
    b = Bench(dut); await b.up(); await b.load('ws2812'); b.rec = []; v = [0xFF00, 0xA55A, 0x1234]
    await b.push(0, *v); await b.clk(3000); s = [x >> 8 & 1 for x in b.rec]; e = [i for i in range(1, len(s)) if s[i] != s[i - 1]]
    hi = [(y - x) * TCK for x, y in zip(e[::2], e[1::2])]; per = [(y - x) * TCK for x, y in zip(e[::2], e[2::2])]
    bits = [int(h > 600) for h in hi]; assert pack(bits) == v
    assert all(250 <= h <= 550 or 650 <= h <= 950 for h in hi) and all(650 <= p <= 1850 for p in per if p < 5000), (min(hi), max(hi))

@cocotb.test()
async def uart_lane(dut):
    """Asynchronous transmit and receive by the lanes: parity, appended CRC and its check."""
    from test_proto import uart_decode, uart_wave, crc16
    b = Bench(dut); b.ext[8] = 1; await b.up(); await b.load('uart_lane', lown=0b0100); d = [0x11, 3, 0x80, 0xFF, 0]
    b.rec = []; await b.push(0, *d, 0x100); await b.until(lambda: len(b.rec) > 8 * 11 * 530, 60000)
    got = uart_decode([x >> 8 & 1 for x in b.rec], par=True)
    assert all(p and s for _, p, s in got) and bytes(c for c, _, _ in got) == bytes(d) + crc16(bytes(d)), got
    for flip in (0, 1):
        x = bytearray(bytes(d[:3]) + crc16(bytes(d[:3]))); x[1] ^= flip; w, _ = uart_wave(8, x, b.n * TCK + 1000, par=True); b.dev = [w]
        r = await b.pop(len(x) + 2); assert r[:-2] == list(x) and r[-2] >> 15 and (r[-1] == 0) == (flip == 0), [hex(v) for v in r]

@cocotb.test()
async def flags(dut):
    """Edits that arrive too late are dropped whole and reported; so are refused settings, a fifth edit and a full tap."""
    from test_eth import frame, play, fcs_ok
    b = Bench(dut); b.ext[8] = 1; await b.up()
    cfg = '\n.thread 0\n cfg l0.pins, 8|8<<4\n cfg l0.per,6\n cfg l0.sof,0xFFAB\n cfg l0.polyl,0x1DB7\n cfg l0.polyh,0x04C1\n cfg l0.width,32\n cfg l0.mode,0x61\n cfg l0.cmd,2\n'
    wait = ' lc 20\nw: lget r0,0\n djnz w\n'; end = 'e: lget r0,0\n tst r0,0x8000\n jz e\nf: jact0 f\n get r1,l0.stat\n push host,r1\n halt\n'
    f = frame(bytes(range(40)))
    for body, bit, want in ((wait + ' cfg l0.epos, 10*8\n cfg l0.edat, 0xFF00\n', 2, f), (wait + ' cfg l0.per, 7\n', 16, f),
                            (''.join(f' cfg l0.epos,{8 * k}\n cfg l0.edat,0\n' for k in range(40, 45)) + wait, 4, f), (wait + ' lc 255\nz: nop\n djnz z\n', 4, f)):
        await b.wr(2, 0, [0]); await b.load(cfg + body + end); got, *_ = await play(b, [f])
        st = (await b.pop(1))[0]; assert st & 0x1E == bit and got == [want], (body, hex(st), got == [want])
    # an edit without a release must come out invalid and say so
    await b.wr(2, 0, [0]); await b.load(cfg + ' cfg l0.epos,400\n cfg l0.edat,0x0101|0x8000\n' + end); got, *_ = await play(b, [f])
    assert (await b.pop(1))[0] & 8 and not fcs_ok(got[0]) and got[0] != f
    pc = await b.rd(2, 16, 4); assert pc[0] > 8 and pc[1:] == [0, 0, 0]

@cocotb.test()
async def gaps(dut):
    """Small behaviours that the second fault-injection round showed untested."""
    b = Bench(dut); await b.up()
    # thread 2 sits at 300 so its pc can be read; it owns no lane, so lane status reads 0 and a bad opcode flag clears
    await b.load('\n.thread 2\n.org 290\n get r0, l0.stat\n push host, r0\n get r0, l1.ipos\n push host, r0\n.org 300\nx: jmp x\n.org 294\n jmp x\n')
    assert await b.pop(2) == [0, 0]; assert await b.rd(2, 16, 4) == [0, 0, 300, 0]
    await b.wr(0, 1000, [0, 0x2000]); await b.wr(2, 4, [500]); await b.wr(2, 0, [5]); await b.clk(60); assert (await b.rd(2, 0)) == [4]      # opcode 2 stops thread 0 only
    # an idle output is high from the start; a transmission that runs dry says so
    await b.wr(2, 0, [0]); await b.load('\n.thread 0\n cfg l0.pins, 8<<4\n cfg l0.per, 6\n cfg l0.mode, 0x51\n pop r0\n lput 0, r0\nw: jact0 w2\n jmp w\nw2: jact0 w2\n get r1, l0.stat\n push host, r1\n halt\n')
    await b.clk(60); assert b.uo >> 2 & 1; b.rec = []; await b.push(0, 0xA5); assert (await b.pop(1))[0] & 0x20
    assert b.uo >> 2 & 1
