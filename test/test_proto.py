import random
import cocotb
from bench import *
BIT = 1e9 / 115200 / TCK                     # clocks

def uart_wave(pin, data, t0, par=False, gap=0, bit=1e9 / 115200):
    e, t, lv = [], t0, 1
    for c in data:
        b = [0] + [c >> i & 1 for i in range(8)] + ([bin(c).count('1') & 1] if par else []) + [1]
        for x in b:
            if x != lv: e.append((t, x)); lv = x
            t += bit
        t += gap
    return Wave(pin, e), t

def uart_decode(s, par=False, bit=BIT):
    """Independent receiver: majority of three samples around each bit centre. Returns (byte, parity ok, stop ok)."""
    out, i, n, w = [], 1, 10 if not par else 11, int(bit / 13)
    while i < len(s) - int(n * bit):
        if s[i - 1] and not s[i]:
            q = [sum(s[int(i + (k + .5) * bit) + d] for d in (-w, 0, w)) >= 2 for k in range(n)]
            c = sum(q[1 + k] << k for k in range(8))
            out.append((c, (not par) or q[9] == bin(c).count('1') % 2, q[-1])); i += int((n - .6) * bit)
        i += 1
    return out

@cocotb.test()
async def uart(dut):
    b = Bench(dut); b.ext[8] = 1; await b.up(); await b.load('uart')
    R = random.Random(1); tx = [R.randrange(256) for _ in range(5)] + [0, 255]; rx = [R.randrange(256) for _ in range(5)] + [0, 255]
    b.rec = []; w, end = uart_wave(8, rx, b.n * TCK + 1000, bit=1e9 / 115200 * 1.02); b.dev.append(w)   # sender 2% slow
    await b.push(0, *tx)
    got = await b.pop(len(rx))
    await b.until(lambda: len(b.rec) > 8 * 10.5 * BIT, 200000)
    assert got == rx, (got, rx)
    d = uart_decode([x >> 8 & 1 for x in b.rec])
    assert d == [(c, True, True) for c in tx], (d, tx)

class SpiSlave:
    """Any mode. Samples and shifts on the edges the mode defines; checks setup time."""
    def __init__(s, cpol, cpha, reply): s.pol, s.pha, s.rep, s.got, s.st, s.p = cpol, cpha, list(reply), [], None, (cpol, 1); s.min = 1 << 30; s.last = 0
    def __call__(s, b):
        sck, mosi, cs = b.uo >> 2 & 1, b.uo >> 3 & 1, b.uo >> 4 & 1; ps, pc = s.p; s.p = (sck, cs)
        if mosi != getattr(s, 'm', mosi): s.last = b.n
        s.m = mosi
        if cs:
            if s.st and len(s.st[0]) == 8: s.got.append(int(''.join(map(str, s.st[0])), 2))
            s.st = None; b.ext[8] = 0; return
        if pc: assert sck == s.pol, 'SCK idles at the wrong level'; s.st = [[], s.rep.pop(0), 0]
        if s.st is None: return
        def put():
            b.ext[8] = s.st[1] >> 7 - s.st[2] & 1 if s.st[2] < 8 else 0; s.st[2] += 1
        if pc and not s.pha: put()
        if sck != ps:
            lead = sck != s.pol
            if lead != bool(s.pha): s.st[0].append(mosi); s.min = min(s.min, b.n - s.last)
            else: put()

@cocotb.test()
async def spi_modes(dut):
    R = random.Random(2); b = Bench(dut); b.ext[8] = 0; await b.up()
    for mode in range(4):
        await b.wr(2, 0, [0]); tx, rx = [[R.randrange(256) for _ in range(4)] for _ in range(2)]
        await b.load('spi_controller', CPOL=mode >> 1, CPHA=mode & 1); await b.clk(40)
        s = SpiSlave(mode >> 1, mode & 1, rx); b.dev = [s]
        await b.push(0, *tx); got = await b.pop(4); await b.clk(60)
        assert got == rx and s.got == tx, (mode, got, rx, s.got, tx)
        assert s.min >= 7, s.min

@cocotb.test()
async def spi_target(dut):
    R = random.Random(3); b = Bench(dut); b.ext.update({8: 0, 9: 0, 10: 1}); await b.up(); await b.load('spi_target')
    for half in (30, 12, 8):                      # 1, 2.5 and 3.75 MHz
        tx, rep = R.randrange(256), R.randrange(256); await b.push(0, rep); await b.clk(200)
        b.ext[10] = 0; await b.clk(30); got = 0
        for i in range(8):
            b.ext[9] = tx >> 7 - i & 1; await b.clk(half); got = got << 1 | b.uo >> 2 & 1
            b.ext[8] = 1; await b.clk(half); b.ext[8] = 0
        await b.clk(20); b.ext[10] = 1
        assert (await b.pop(1)) == [tx] and got == rep, (half, tx, hex(got), hex(rep))

class I2cMem:
    """Bit-level target with a 256-byte memory, clock stretching and timing checks in ns.

    Data must be valid tVD after SCL falls. The standard excuses a device that holds SCL low for longer: then tSU;DAT counts."""
    def __init__(s, addr, lim, stretch=0): s.a, s.lim, s.sx = addr, lim, stretch; s.mem = bytearray(range(256)); s.p = (1, 1); s.st = 'idle'; s.t = dict(r=0, f=0, d=0, s=0, p=0, chip=0, own=0); s.drv = 1; s.hold = 0; s.m = {}
    def chk(s, k, v): s.m[k] = min(s.m.get(k, 1e9), v); assert v >= s.lim[k], f'{k} {v:.0f} ns < {s.lim[k]}'
    def __call__(s, b):
        sda, scl = b.pads & 1, b.pads >> 1 & 1; pd, pc = s.p; s.p = (sda, scl); n = b.n * TCK; T = s.t
        if scl and pc and sda != pd:
            if pd:
                if T['r']: s.chk('tBUF', n - T['p']) if s.st == 'idle' and T['p'] else s.chk('tSU;STA', n - T['r'])
                s.st, s.bits, s.byte, s.drv = 'addr', [], 0, 1; T['s'] = n
            else: s.st = 'idle'; s.drv = 1; s.chk('tSU;STO', n - T['r']); T['p'] = n
        elif sda != pd:
            T['d'] = n
            if n - T['own'] > 2 * TCK: T['chip'] = n                       # the chip moved SDA, not this device
        if scl and not pc:
            low = n - T['f']; s.chk('tLOW', low)
            if T['d'] > T['f']: s.chk('tSU;DAT', n - T['d'])
            if T['chip'] > T['f']:
                valid = T['chip'] - T['f']; s.chk('tHD;DAT', valid)
                if low < 1.3 * s.lim['tLOW']: s.m['tVD'] = max(s.m.get('tVD', 0), valid); assert valid <= s.lim['tVD']
            if T['r'] and s.st != 'idle': s.m['per'] = min(s.m.get('per', 1e9), n - T['r'])
            T['r'] = n
            if s.st != 'idle': s.bits.append(sda)
        if pc and not scl:
            if T['r'] > T['s']: s.chk('tHIGH', n - T['r'])
            else: s.chk('tHD;STA', n - T['s'])
            T['f'] = n; s.hold = s.sx; was = s.drv; s._fall(); T['own'] = n if s.drv != was else T['own']
        if s.hold: s.hold -= 1
        b.ext[0] = 0 if not s.drv else None; b.ext[1] = 0 if s.hold else None
    def _fall(s):
        if s.st == 'idle': return
        k = len(s.bits)
        if s.st == 'read':
            if k == 9:
                if s.bits[8]: s.st = 'idle'; s.drv = 1; return
                s.ptr = (s.ptr + 1) & 255; s.bits = []; k = 0
            s.drv = s.mem[s.ptr] >> 7 - k & 1 if k < 8 else 1; return
        if k == 8:
            v = int(''.join(map(str, s.bits)), 2); s.byte += 1
            if s.byte == 1 and v >> 1 != s.a: s.st = 'idle'; return
            s.v = v; s.drv = 0
        elif k == 9:
            s.bits = []; s.drv = 1
            if s.byte == 1:
                if s.v & 1: s.st = 'read'; s.drv = s.mem[s.ptr] >> 7
            elif s.byte == 2: s.ptr = s.v
            else: s.mem[s.ptr] = s.v; s.ptr = (s.ptr + 1) & 255

FM = {'tLOW': 1300, 'tHIGH': 600, 'tSU;STA': 600, 'tHD;STA': 600, 'tSU;STO': 600, 'tSU;DAT': 100, 'tHD;DAT': 300, 'tVD': 900, 'tBUF': 1300}
SM = {'tLOW': 4700, 'tHIGH': 4000, 'tSU;STA': 4700, 'tHD;STA': 4000, 'tSU;STO': 4000, 'tSU;DAT': 250, 'tHD;DAT': 300, 'tVD': 3450, 'tBUF': 4700}

@cocotb.test()
async def i2c_controller(dut):
    for T, lim, fmax, stretch in ((30, FM, 400e3, 0), (30, FM, 400e3, 300), (120, SM, 100e3, 0)):
        b = Bench(dut) if T == 30 and not stretch else b
        if T == 30 and not stretch: await b.up()
        await b.wr(2, 0, [0]); m = I2cMem(0x50, lim, stretch); b.ext.update({0: None, 1: None})
        await b.load('i2c_controller', T=T); await b.clk(100); b.dev = [m]
        R = lambda ack, v: v << 1 | ack
        await b.push(0, 0x9A0, 0x810, 0x8C3, 0xA5E)                      # write C3 5E at 0x10
        assert await b.pop(4) == [R(0, 0xA0), R(0, 0x10), R(0, 0xC3), R(0, 0x5E)]
        await b.push(0, 0x9A0, 0x810, 0x9A1); assert [x & 1 for x in await b.pop(3)] == [0, 0, 0]
        await b.push(0, 0x0FF, 0xAFF); assert await b.pop(2) == [R(0, 0xC3), R(1, 0x5E)]
        await b.push(0, 0xB22); assert (await b.pop(1))[0] & 1 == 1, 'absent address must NACK'
        await b.clk(T * 20)
        dut._log.info(f'T={T} stretch={stretch} worst timing ns: ' + ' '.join(f'{k}={v:.0f}' for k, v in m.m.items()))
        assert m.mem[0x10:0x12] == b'\xc3\x5e' and 1e9 / m.m['per'] <= fmax * 1.001 and m.st == 'idle'

@cocotb.test()
async def i2c_target(dut):
    b = Bench(dut); b.ext.update({0: None, 1: None}); await b.up(); await b.load('i2c_target'); await b.clk(100)
    seen = dict(scl=1, low=0, fell=0); moved = []
    def watch(b):                                # how long after SCL falls the chip moves SDA
        low, scl = I(b.dut.uio_oe.value) & 1, b.pads >> 1 & 1
        if seen['scl'] and not scl: seen['fell'] = b.n
        if low != seen['low'] and not scl: moved.append((b.n - seen['fell']) * TCK)
        seen.update(scl=scl, low=low)
    b.dev = [watch]; q = 37                                       # quarter bit: about 400 kHz
    async def line(sda=None, scl=None):
        if sda is not None: b.ext[0] = None if sda else 0
        if scl is not None: b.ext[1] = None if scl else 0
        await b.clk(q)
    async def start(): await line(sda=1); await line(scl=1); await line(sda=0); await line(scl=0)
    async def stop(): await line(sda=0); await line(scl=1); await line(sda=1); await b.clk(q * 2)
    async def byte(v, ack=1):
        r = 0
        for x in [v >> 7 - i & 1 for i in range(8)] + [ack]:
            await line(sda=x); await line(scl=1); r = r << 1 | b.pads & 1; await b.clk(q); await line(scl=0)
        return r >> 1, r & 1
    R = random.Random(4); data = [R.randrange(256) for _ in range(4)]
    await start(); assert (await byte(0xA0))[1] == 0; assert (await byte(0x33))[1] == 0
    for d in data: assert (await byte(d))[1] == 0
    await stop()
    await start(); assert (await byte(0x42))[1] == 1, 'other address must not be acknowledged'; await stop()
    await start(); assert (await byte(0xA0))[1] == 0; assert (await byte(0x33))[1] == 0
    await start(); assert (await byte(0xA1))[1] == 0           # repeated START
    got = [(await byte(0xFF, ack=int(i == 3)))[0] for i in range(4)]; await stop()
    dut._log.info(f'SDA moves {min(moved):.0f} to {max(moved):.0f} ns after SCL falls, {len(moved)} times')
    assert got == data and FM['tHD;DAT'] <= min(moved) and max(moved) <= FM['tVD'], (got, data, moved)

def crc16(d):
    c = 0xFFFF
    for x in d:
        c ^= x
        for _ in range(8): c = c >> 1 ^ (0xA001 if c & 1 else 0)
    return c.to_bytes(2, 'little')

@cocotb.test()
async def modbus(dut):
    """Forged value, correct CRC and parity; a broken frame stays broken; other registers untouched."""
    assert crc16(b'123456789') == b'\x37\x4b'
    b = Bench(dut); b.ext[8] = 1; await b.up(); await b.load('modbus_rewrite', GAP=12000)
    f = lambda d: d + crc16(d); hit = f(bytes([0x11, 6, 0, 1, 0x12, 0x34])); miss = f(bytes([0x11, 6, 0, 2, 0x12, 0x34])); bad = hit[:-1] + bytes([hit[-1] ^ 1])
    b.rec = []; n0 = b.n; res = []
    for i, x in enumerate((hit, miss, bad)):
        w, t = uart_wave(8, x, b.n * TCK + 2000, par=True); b.dev = [w]; n1 = len(b.rec)
        await b.until(lambda: b.n * TCK > t, 10 ** 6); await b.clk(13500)
        d = uart_decode([v >> 8 & 1 for v in b.rec[n1:]], par=True); assert all(p and s for _, p, s in d), d
        res.append(bytes(c for c, _, _ in d))
    ok = lambda r: crc16(r[:-2]) == r[-2:]
    dut._log.info(f'{[r.hex() for r in res]}')
    assert res[0] == f(bytes([0x11, 6, 0, 1, 0, 0xFF])) and res[1] == miss
    assert res[2][:6] == res[0][:6] and not ok(res[2])
