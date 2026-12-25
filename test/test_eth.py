import os, random, zlib
import cocotb
from bench import *
from scapy.all import ARP, Dot1Q, Dot3, Ether, ICMP, IP, IPOption_Router_Alert, IPv6, LLC, Raw, STP, TCP, UDP

def frame(payload, port=5000):
    p = Ether(dst='02:00:00:00:00:01', src='02:00:00:00:00:02') / IP(src='10.0.0.2', dst='10.0.0.1') / UDP(sport=1234, dport=port, chksum=0) / Raw(payload)
    b = bytes(p); b += bytes(max(0, 60 - len(b)))
    return b + zlib.crc32(b).to_bytes(4, 'little')
fcs_ok = lambda f: len(f) > 4 and zlib.crc32(f[:-4]).to_bytes(4, 'little') == f[-4:]

MACS, ADDR = dict(dst='02:00:00:00:00:01', src='02:00:00:00:00:02'), dict(src='10.0.0.2', dst='10.0.0.1')
def on_wire(p):
    b = bytes(p); b += bytes(max(0, 60 - len(b)))
    return b + zlib.crc32(b).to_bytes(4, 'little')
def order(price, before=b'BUY 100@', ip={}, **udp):
    """A UDP message with a price from byte 50 of the frame on, and with a UDP checksum unless told otherwise."""
    return on_wire(Ether(**MACS) / IP(**ADDR, **ip) / UDP(**{'sport': 1234, 'dport': 5000, **udp}) / Raw(before + price))
def others():
    """Traffic that is not for a program that looks for UDP port 5000 in IPv4. Where it can, it has 5000 at the same place."""
    data, udp = Raw(b'9' * 40), UDP(sport=1234, dport=5000)
    return [on_wire(p) for p in (
        Ether(**MACS) / ARP(hwsrc=MACS['src'], psrc='10.0.0.2', pdst='10.0.0.1'), Ether(**MACS) / IP(**ADDR) / ICMP() / data,
        Ether(**MACS) / IP(**ADDR) / TCP(sport=50000, dport=5000) / data, Ether(**MACS) / IPv6(src='fe80::2', dst='fe80::1') / udp / data,
        Ether(**MACS) / Dot1Q(vlan=5) / IP(**ADDR) / udp / data, Dot3(**MACS) / LLC() / STP(),
        Ether(**MACS) / IP(**ADDR, proto=2, options=[IPOption_Router_Alert()]) / data)]

def pair_ok(rec, frames):
    """uo2 and uo3 drive a line pair: opposite while a frame is sent, both low between frames. A frame ends high for 2.5 to 4.5 bit times."""
    p = [x >> 8 & 3 for x in rec]; busy = [i for i in range(1, len(p)) if bool(p[i]) != bool(p[i - 1])]
    high = [next(n for n in range(99) if p[end - 1 - n] != 1) for end in busy[1::2]]          # clocks since the last rising edge
    return 3 not in p and {1, 2} <= set(p) and len(busy) == 2 * frames and all(15 <= n <= 27 for n in high)

async def play(b, frames, out=8, ppm=0, jitter=0, seed=1, gaps=None):
    """Send frames into ui3, return (frames seen on uo2, sample index where each input began)."""
    R = random.Random(seed); t = b.n * TCK + 3000; edges, starts = [], []
    for f, gap in zip(frames, gaps or [9600] * len(frames)):
        starts.append(t); e = manchester_edges(bits_lsb(PRE + f), t, 100 * (1 + ppm * 1e-6))
        edges += [(x + R.uniform(-jitter, jitter), v) for x, v in e]; t += len(PRE + f) * 800 + gap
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
    assert pair_ok(b.rec, 4)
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
    assert await b.pop(4) == [0] * 4 and (await b.rd(2, 1))[0] >> 13 == 0              # no flags, no alarm

@cocotb.test()
async def ordinary(dut):
    """Everything on a normal network that is not a message for the rewriter passes bit for bit and without an alarm."""
    b = Bench(dut); b.ext[8] = 1; await b.up(); await b.load('eth_rewrite')
    sent = others() + [order(b'0100'), order(b'010', chksum=0), order(b'0100', ip=dict(options=[IPOption_Router_Alert()]), chksum=0),
                       order(b'0100', ip=dict(flags='MF'), chksum=0), order(b'0100', ip=dict(frag=0x1F00), chksum=0)]
    got, *_ = await play(b, sent)
    assert got == sent and (await b.rd(2, 1))[0] >> 13 == 0

@cocotb.test()
async def limit(dut):
    """An order above the limit, or one that cannot be read, leaves with one byte inverted and so with a bad FCS, and each is reported.
    All else passes bit for bit. Then orders above the limit that noise has already hit in that byte. The last two orders end with the
    price, so the checksum is all that is left to spoil."""
    b = Bench(dut); b.ext[8] = 1; await b.up(); await b.load('eth_limit')
    async def go(sent):
        got, *_ = await play(b, sent); status = (await b.rd(2, 1))[0]; await b.wr(2, 1, [0x2000]); n = status >> 8 & 15
        return got, await b.pop(n) if n else [], status >> 13
    good = others() + [order(p) for p in (b'0000', b'0099', b'0098 ACME')] + [order(b'0100', dport=5001)]
    assert await go(good) == (good, [], 0)
    end = b'x' * 14
    for bad in ([order(p) for p in (b'0100', b'0101 ACME', b'9999', b' 099', b'000:', b'009')],
                [order(b'0001', ip=ip) for ip in (dict(options=[IPOption_Router_Alert()]), dict(flags='MF'), dict(frag=1))]):
        got, words, alarm = await go(bad)
        assert words == [8] * len(bad) and alarm == 1, (words, alarm)
        for g, f in zip(got, bad): assert fcs_ok(f) and not fcs_ok(g) and [x ^ y for x, y in zip(g, f) if x != y] == [255] and len(g) == len(f)
    hit = lambda noise: bytes(x ^ noise * (i == 57) for i, x in enumerate(order(b'0100')))
    for noise in range(8):
        got, words, alarm = await go([hit(1 << noise)]); assert not fcs_ok(got[0]) and words == [8] and alarm == 1, noise
    got, words, alarm = await go([hit(255)]); assert fcs_ok(got[0]) and words == [8] and alarm == 1         # only the alarm tells
    await b.wr(2, 0, [0]); await b.load('eth_limit', WHERE=56)
    good, bad = order(b'0099', before=end), order(b'0100', before=end); assert len(good) == 64
    got, words, alarm = await go([good, bad])
    assert got[0] == good and words == [8] and alarm == 1 and len(got[1]) == 64 and not fcs_ok(got[1]) and got[1][:60] == bad[:60]

@cocotb.test()
async def link(dut):
    """A quiet line gets link pulses of 100 ns. Frames that begin before, during or after a pulse are edited, or pass the limit check,
    and arrive valid."""
    b = Bench(dut); b.ext[8] = 1; await b.up(); R = random.Random(2)
    def pulses(rec):
        p = [x >> 8 & 3 for x in rec]; up = [i for i in range(1, len(p)) if p[i] == 1 and p[i - 1] == 0]
        return [i for i in up if p[i:i + 7] == [1] * 6 + [0]]
    for name, f, field in (('eth_rewrite', [frame(bytes(R.randrange(256) for _ in range(18))) for _ in range(40)], b'\xde\xad\xbe\xef'),
                           ('eth_limit', [order(b'0042') for _ in range(40)], b'0042')):
        await b.wr(2, 0, [0]); await b.load(name, QUIET=150)
        b.rec = []; await b.clk(12000); quiet = pulses(b.rec); every = {y - x for x, y in zip(quiet, quiet[1:])}
        assert {x >> 8 & 3 for x in b.rec} == {0, 1} and sum(x >> 8 & 1 for x in b.rec) == 6 * len(quiet)
        dut._log.info(f'{name}: link pulses every {every} clocks with QUIET = 150'); assert len(every) == 1 and 2400 <= min(every) < 2450
        got, _, n0, st = await play(b, f[:1], gaps=[60000]); end = st[0] / TCK - n0 + len(PRE + f[0]) * 48
        due = min(i for i in pulses(b.rec) if i > end) - end                 # clocks from the end of a frame to the next pulse
        got, *_ = await play(b, f, gaps=[due * TCK - 1800 + 75 * i for i in range(40)])     # from 1.8 us before it to 1.1 us after
        good = [g[50:54] == field and fcs_ok(g) and g[:50] + g[54:-4] == s[:50] + s[54:-4] for g, s in zip(got, f)]
        assert len(got) == 40 and all(good), (name, good)

@cocotb.test()
async def stress(dut):
    """Every edge up to 13.5 ns early or late, the most that 802.3 (14.3.1.3.1) asks a receiver to accept. A clock 200 ppm off drifts
    through all phases during the long frame; with equal clocks each short frame starts 2.1 ns further on. JITTER=20 in the environment breaks it."""
    b = Bench(dut); b.ext[8] = 1; await b.up(); await b.load('eth_rewrite')
    R = random.Random(3); jitter = float(os.environ.get('JITTER', 13.5))
    for ppm, sizes in ((200, (700, 18)), (-200, (700, 18)), (0, (60,) * 8)):
        sent = [frame(bytes(R.randrange(256) for _ in range(n))) for n in sizes]
        got, *_ = await play(b, sent, ppm=ppm, jitter=jitter, seed=ppm, gaps=[9602.1] * len(sizes))
        assert [fcs_ok(g) for g in got] == [True] * len(sizes), (jitter, ppm, [len(g) for g in got])
        assert all(g[50:54] == b'\xde\xad\xbe\xef' for g in got)

@cocotb.test()
async def tail(dut):
    """Length never looked at: random payload, odd sizes, +-200 ppm."""
    b = Bench(dut); b.ext[8] = 1; await b.up(); await b.load('eth_tail'); R = random.Random(9)
    for ppm in (200, -200):
        raw = [bytes(R.randrange(256) for _ in range(n)) for n in (60, 333, 71)]; sent = [r + zlib.crc32(r).to_bytes(4, 'little') for r in raw]
        sent[2] = sent[2][:30] + bytes([sent[2][30] ^ 1]) + sent[2][31:]
        got, *_ = await play(b, sent, ppm=ppm, jitter=8, seed=5)
        assert [len(g) for g in got] == [len(s) for s in sent] and [fcs_ok(g) for g in got] == [True, True, False]
        for g, s in zip(got, sent): assert g[:-4] == s[:20] + b'\x5a' + s[21:-4]
    assert (await b.rd(2, 1))[0] >> 13 == 0

@cocotb.test()
async def port(dut):
    """Transmit judged by the reference decoder, zlib and scapy; receive fed by the reference encoder."""
    b = Bench(dut); b.ext[8] = 1; await b.up(); await b.load('eth_port', lown=0b0100)
    f = frame(b'Slipstream sends this frame by itself.!')[:-4]; w = [f[i] | (f[i + 1] if i + 1 < len(f) else 0) << 8 for i in range(0, len(f), 2)]
    await b.wr(1, 0, w); b.rec = []; await b.push(0, len(f)); await b.clk(6500)
    assert pair_ok(b.rec, 1); got = to_bytes(after_sfd(decode_manchester([x >> 8 & 1 for x in b.rec])[0]))
    assert got[:-4] == f and fcs_ok(got); p = Ether(got[:-4]); assert p[UDP].dport == 5000 and bytes(p[Raw]).startswith(b'Slipstream')
    for n, flip in ((61, 0), (64, 1)):
        x = bytearray(frame(bytes(range(n)))); x[40] ^= flip; await play(b, [bytes(x)], ppm=100, jitter=8)
        r = (await b.pop(1))[0]; assert r & 0x7FFF == len(x) and r >> 15 == flip, hex(r)
        m = await b.rd(1, 512, (len(x) + 1) // 2); assert b''.join(v.to_bytes(2, 'little') for v in m)[:len(x)] == bytes(x)

@cocotb.test()
async def tail_delay(dut):
    """Measure the delay of tail mode the same way as for position mode: the shift that best aligns output with input."""
    b = Bench(dut); b.ext[8] = 1; await b.up(); await b.load('eth_tail'); R = random.Random(2)
    r = bytes(R.randrange(256) for _ in range(300)); got, s, n0, st = await play(b, [r + zlib.crc32(r).to_bytes(4, 'little')]); assert fcs_ok(got[0])
    inp = b.inlog[n0:]; lo = int(st[0] / TCK) - n0 + 6000; score = lambda d: sum(inp[i] == s[i + d] for i in range(lo, lo + 4000))
    best = max(range(0, 400), key=score); assert score(best) > 3600
    dut._log.info(f'tail mode delay {best} clocks = {best * TCK:.0f} ns = {best * TCK / 100:.1f} bit times'); assert best * TCK < 4300
