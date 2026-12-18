# SPDX-License-Identifier: Apache-2.0
"""Pin-level test bench. One coroutine steps every clock: it reads the pads, runs the device models,
and drives the inputs. Device models and decoders here know nothing about the chip's insides."""
import os, sys
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(H, '..', 'sw'))
from ssasm import assemble
FW = os.path.join(H, '..', 'firmware')
TCK = 16.666                      # ns

def I(x):
    return int(x) if x.is_resolvable else int(''.join(c if c in '01' else '0' for c in str(x)), 2)

class Bench:
    def __init__(s, dut):
        s.dut, s.n, s.dev, s.rec = dut, 0, [], None
        s.ui, s.ext = 0b100, {}                       # host pins; pad -> driven value
        s.pull = 0xFF                                 # uio pads are pulled up
        s.pads, s.uo, s.fight = 0xFF, 0, 0

    async def up(s):
        d = s.dut; d.ena.value = 1; d.rst_n.value = 0; d.ui_in.value = s.ui; d.uio_in.value = 0xFF
        cocotb.start_soon(Clock(d.clk, 16666, unit='ps').start())
        await ClockCycles(d.clk, 5); await FallingEdge(d.clk); d.rst_n.value = 1
        cocotb.start_soon(s._run()); await s.clk(5)

    async def _run(s):
        d = s.dut
        while True:
            await FallingEdge(d.clk)
            oe, o, uo = I(d.uio_oe.value), I(d.uio_out.value), I(d.uo_out.value)
            ext = s.ext; em = ev = 0
            for p, v in ext.items():
                if p < 8 and v is not None: em |= 1 << p; ev |= v << p
            # wired-AND: any driver at 0 wins; undriven pads follow the pull
            s.fight |= oe & em & (o ^ ev) & ~s.od
            s.pads = ((o | ~oe) & (ev | ~em) & (oe | em | s.pull)) & 0xFF
            s.uo = uo
            for f in s.dev: f(s)
            for p, v in ext.items():
                if p >= 8: s.ui = s.ui & ~(1 << (p - 5)) | (v or 0) << (p - 5)
            d.uio_in.value = s.pads; d.ui_in.value = s.ui
            if s.rec is not None: s.rec.append(s.pads | (uo >> 2) << 8)
            s.n += 1
    od = 0

    async def clk(s, n): await ClockCycles(s.dut.clk, n)

    async def until(s, f, limit, what='condition'):
        for _ in range(limit):
            if f(): return
            await RisingEdge(s.dut.clk)
        raise AssertionError(f'timed out waiting for {what}')

    # -------- host SPI, mode 0
    async def spi(s, data, rd=0, half=4):
        got = 0; s.ui &= ~4; await s.clk(half)
        bits = ''.join(f'{b:08b}' for b in data) + '0' * rd
        for c in bits:
            s.ui = s.ui & ~3 | (c == '1') << 1; await s.clk(half)
            got = got << 1 | s.uo & 1; s.ui |= 1; await s.clk(half); s.ui &= ~1
        await s.clk(half); s.ui |= 4; await s.clk(half * 2)
        return got & ((1 << rd) - 1)

    async def wr(s, sp, ad, words):
        w = 0x8000 | sp << 12 | ad
        await s.spi(b''.join(x.to_bytes(2, 'big') for x in [w, *words]))

    async def rd(s, sp, ad, n=1):
        v = await s.spi((sp << 12 | ad).to_bytes(2, 'big') + b'\0', 16 * n)
        return [v >> 16 * (n - 1 - i) & 0xFFFF for i in range(n)]

    async def load(s, name, run=None, mask=None, lown=0, **defs):
        src = open(os.path.join(FW, name + '.s'), encoding='utf8').read() if not name.startswith('\n') else name
        p = assemble(src, defs)
        await s.wr(0, 0, [h for w in p.words for h in (w & 0xFFFF, w >> 16)])
        await s.wr(2, 4, [p.entry.get(t, 0) for t in range(4)])
        await s.wr(2, 8, mask or [0x3FFF] * 4); await s.wr(2, 12, [lown])
        await s.wr(2, 0, [run if run is not None else sum(1 << t for t in p.entry)])
        return p

    async def push(s, t, *v):
        for x in v:
            while (await s.rd(2, 2))[0] >> t & 1: pass
            await s.wr(3, t, [x])

    async def pop(s, n=1, limit=4000):
        out = []
        for _ in range(limit):
            h, d = await s.rd(3, 0, 2)
            if h >> 15: out.append(d)
            if len(out) == n: return out
        raise AssertionError(f'host queue gave {len(out)} of {n} words')

# ---------------------------------------------------------------- independent line models (time based)
def manchester_edges(bits, t0, bit=100.0, idle=1):
    """(time, level) list for 10BASE-T style Manchester: 1 is low then high. Ends with a 3-bit high."""
    lv, out, t = idle, [], t0
    for b in bits:
        for half in ((0, 1) if b else (1, 0)):
            if half != lv: out.append((t, half)); lv = half
            t += bit / 2
    if lv != 1: out.append((t, 1))
    return out

class Wave:
    """Plays edges on a pad. Edge times are absolute ns, so they need not align with the chip's clock."""
    def __init__(s, pin, edges, idle=1): s.pin, s.e, s.i, s.v = pin, sorted(edges), 0, idle
    def __call__(s, b):
        t = b.n * TCK
        while s.i < len(s.e) and s.e[s.i][0] <= t: s.v = s.e[s.i][1]; s.i += 1
        b.ext[s.pin] = s.v

def decode_manchester(samples, bit=100.0):
    """Recover bits from per-clock samples by integrating each half cell against an ideal clock that is
    re-aligned on every mid-cell edge. Returns a list of frames (bit lists)."""
    e = [(i * TCK, samples[i]) for i in range(1, len(samples)) if samples[i] != samples[i - 1]]
    frames, cur, last = [], [], None
    for t, v in e:
        if last is None: cur, last = [v], t; continue
        d = t - last
        if d > 1.6 * bit:
            if len(cur) > 20: frames.append(cur)
            cur, last = [v], t
        elif d > 0.74 * bit: cur.append(v); last = t
    if len(cur) > 20: frames.append(cur)
    return frames

def bits_lsb(data): return [b >> i & 1 for b in data for i in range(8)]
def to_bytes(bits): return bytes(sum(bits[i + j] << j for j in range(8)) for i in range(0, len(bits) - 7, 8))
def after_sfd(bits):
    for i in range(len(bits) - 7):
        if bits[i:i + 8] == [1, 0, 1, 0, 1, 0, 1, 1]: return bits[i + 8:]
    return None
PRE = b'\x55' * 7 + b'\xd5'
