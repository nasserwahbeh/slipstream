import os, random, zlib
import cocotb
from bench import *
from scapy.all import Ether, IP, UDP, Raw

def frame(payload, port=5000):
    p = Ether(dst='02:00:00:00:00:01', src='02:00:00:00:00:02') / IP(src='10.0.0.2', dst='10.0.0.1') / UDP(sport=1234, dport=port, chksum=0) / Raw(payload)
    b = bytes(p); b += bytes(max(0, 60 - len(b)))
    return b + zlib.crc32(b).to_bytes(4, 'little')
fcs_ok = lambda f: len(f) > 4 and zlib.crc32(f[:-4]).to_bytes(4, 'little') == f[-4:]

async def play(b, frames, out=8, ppm=0, jitter=0, seed=1):
    """Send frames into ui3, return (frames seen on uo2, sample index where each input began)."""
    R = random.Random(seed); t = b.n * TCK + 3000; edges, starts = [], []
    for f in frames:
        starts.append(t); e = manchester_edges(bits_lsb(PRE + f), t, 100 * (1 + ppm * 1e-6))
        edges += [(x + R.uniform(-jitter, jitter), v) for x, v in e]; t += len(PRE + f) * 800 + 9600
    b.dev.append(Wave(8, edges)); b.rec = []; n0 = b.n
    await b.clk(int((t - n0 * TCK) / TCK) + 400)
    b.dev.pop(); s = [x >> out & 1 for x in b.rec]
    got = [to_bytes(after_sfd(f) or []) for f in decode_manchester(s)]
    return got, s, n0, starts

@cocotb.test()
async def rewrite(dut):
    """Edited frames carry the new bytes and a good FCS; damaged ones stay damaged; others pass untouched."""
    b = Bench(dut); b.ext[8] = 1; await b.up(); await b.load('eth_rewrite')
    R = random.Random(7); pay = lambda n: bytes(R.randrange(256) for _ in range(n))
    good, other = frame(pay(60)), frame(pay(30), 5001); bad = bytearray(frame(pay(60))); bad[70] ^= 4
    sent = [good, other, bytes(bad), frame(pay(12))]
    got, s, n0, st = await play(b, sent)
    assert len(got) == 4, [len(g) for g in got]
    want = lambda f: f[:50] + b'\xde\xad\xbe\xef' + f[54:]
    for i, (g, f) in enumerate(zip(got, sent)):
        dut._log.info(f'frame {i}: {len(f)} bytes, FCS in {fcs_ok(f)} out {fcs_ok(g)}')
        assert len(g) == len(f) and fcs_ok(g) == fcs_ok(f)
        assert g[:-4] == (f if i == 1 else want(f))[:-4]
    assert got[1] == sent[1]
    # delay: shift that best lines up the untouched frame's input waveform with its output, in ns
    lo, hi = int((st[1] / TCK) - n0) + 60, int((st[1] + 60000) / TCK) - n0
    inp = [x for x in b.inlog[n0:]]
    best = max(range(0, 60), key=lambda d: sum(inp[i] == s[i + d] for i in range(lo, hi)))
    dut._log.info(f'delay through the chip: {best} clocks = {best * TCK:.0f} ns = {best * TCK / 100:.2f} bit times')
    assert best * TCK < 250
    dut._log.info(f'host sees status {await b.pop(4)}')

@cocotb.test()
async def stress(dut):
    """Clock error of +-200 ppm and 12 ns of edge jitter, long and short frames."""
    b = Bench(dut); b.ext[8] = 1; await b.up(); await b.load('eth_rewrite')
    R = random.Random(3)
    for ppm, jit in ((200, 12), (-200, 12)):
        sent = [frame(bytes(R.randrange(256) for _ in range(n))) for n in (400, 18, 120)]
        got, *_ = await play(b, sent, ppm=ppm, jitter=jit, seed=ppm)
        assert [fcs_ok(g) for g in got] == [True] * 3, (ppm, [len(g) for g in got])
        assert all(g[50:54] == b'\xde\xad\xbe\xef' for g in got)
