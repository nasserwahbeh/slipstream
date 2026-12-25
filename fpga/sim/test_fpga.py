# SPDX-License-Identifier: Apache-2.0
"""The complete board design, driven by the same Python that will talk to the real board. Nothing here reaches into the chip."""
import pathlib
import sys
import types
import zlib

import cocotb
from cocotb.handle import Force, Release
from cocotb.task import bridge, resume
from cocotb.triggers import FallingEdge, First, ReadOnly, Timer
from cocotb.utils import get_sim_time
from scapy.all import IP, UDP, Ether, wrpcap

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'host'))
import board as B  # noqa: E402
import demo  # noqa: E402

SERIAL_BIT = 12 * 1000 / 60                          # ns, see DIV in tb.v
MODBUS_BIT = 1e9 / 115200


def ns(t): return Timer(t, 'ns', round_mode='round')


class PC:
    """The PC's end of the serial cable."""
    def __init__(self, dut):
        self.dut, self.got = dut, []
        cocotb.start_soon(self._receive())

    async def _receive(self):
        while True:
            await FallingEdge(self.dut.tx)
            await ns(SERIAL_BIT * 1.5)
            value = 0
            for i in range(8):
                x = self.dut.tx.value
                value = None if value is None or not x.is_resolvable else value | int(x) << i
                await ns(SERIAL_BIT)
            assert int(self.dut.tx.value) == 1, 'bad stop bit'
            self.got.append(value)

    @resume
    async def io(self, data, n):
        self.got.clear()
        for byte in data:
            for x in (0, *(byte >> i & 1 for i in range(8)), 1):
                self.dut.rx.value = x
                await ns(SERIAL_BIT)
        for _ in range(4000):
            if len(self.got) >= n:
                reply = self.got[:n]                 # a write returns stale data that nobody reads: unknown is allowed only there
                assert None not in reply or data[0] == 0xA5 and data[2] & 0x80, 'the board sent an unknown value'
                return bytes(x or 0 for x in reply)
            await ns(SERIAL_BIT)
        raise AssertionError(f'{len(self.got)} of {n} reply bytes')


async def start(dut):
    pc = PC(dut)
    await Timer(8, 'us')
    return pc


def connect(pc):
    b = B.Board(None, io=pc.io)
    b.open()
    return b


def simulated_time(scale):
    """demo.py sleeps in simulated time: one of its seconds takes scale microseconds."""
    now = [0.0]

    @resume
    async def sleep(s):
        now[0] += s
        await Timer(max(1, int(s * scale)), 'us')
    return types.SimpleNamespace(sleep=sleep, time=lambda: now[0])


@cocotb.test()
async def link(dut):
    """IDs, both memories, a UART loopback through the chip's own pad, and recovery from a half-sent command."""
    pc = await start(dut)

    @bridge
    def session():
        b = connect(pc)
        c = b.chip
        assert c.read(2, 3) == [0x5353]
        program, data = [i * 0x9E37 & 0xFFFF for i in range(64)], [i * 0x1234 + 7 & 0xFFFF for i in range(64)]
        c.write(0, 960, program)
        c.write(1, 100, data)
        assert c.read(0, 960, 64) == program and c.read(1, 100, 64) == data
        b.load(B.ROOT / 'sw' / 'board' / 'loopback.s', P=40, F=0)
        out = []
        for v in (0, 0x55, 0xFF, 0x81):
            c.push(0, v)
            out.append(c.pop())
        return out

    @bridge
    def again(): return B.Board(None, io=pc.io).read(B.ID)

    assert await session() == [(1, 0), (1, 0x55), (1, 0xFF), (1, 0x81)]
    for x in (0, 1, 0, 1, 0, 0, 1, 0, 1, 1):         # A5, then silence
        dut.rx.value = x
        await ns(SERIAL_BIT)
    await Timer(2700, 'us')                          # the link gives up after 2^TO clocks, and TO is 16 in simulation
    assert await again() == 0x53534631


# ------------------------------------------------------------------------------------------------ the judge
async def soak(dut, flags, us, jumper=0, lenmask=0, patch=lambda text: text):
    pc = await start(dut)
    dut.jumper.value = jumper
    source = patch((demo.FIRMWARE / 'eth_rewrite.s').read_text())

    @bridge
    def go():
        b = connect(pc)
        b.load(source)
        b.write(B.ID, 1)
        b.judge(B.RUN | flags, lenmask)
        return b

    @bridge
    def stop(b):
        b.judge(flags, lenmask)
        return b.counts(), b.delay(), b.chip.alarms()

    b = await go()
    await Timer(us, 'us')
    counts, delay, alarms = await stop(b)
    dut._log.info(f'>> {counts} delay {delay[0]} to {delay[1]} clocks, alarms {alarms}')
    return counts, delay, alarms


def clean(c): return not (c['forged'] or c['lost'] or c['wrong'] or c['missing'])


@cocotb.test()
async def soak_inside(dut):
    """Back-to-back frames, a quarter damaged, a quarter that must pass untouched. No wires."""
    c, delay, _ = await soak(dut, B.UI3_JUDGE | B.LISTEN_INSIDE | B.DAMAGE | B.OTHER, 9000, lenmask=63)
    assert clean(c) and c['ok_good'] > 40 and c['ok_bad'] > 10 and delay == (12, 12)


@cocotb.test()
async def soak_wires(dut):
    """The same through the pins, with two jumper wires."""
    c, _, _ = await soak(dut, B.DAMAGE | B.OTHER, 5000, jumper=1)
    assert clean(c) and c['ok_good'] > 25 and c['ok_bad'] > 5


@cocotb.test()
async def judge_without_chip(dut):
    """With no chip in between, edited frames are 'wrong' and the delay is zero."""
    c, delay, _ = await soak(dut, B.BYPASS | B.DAMAGE | B.OTHER, 4000)
    assert c['wrong'] > 10 and c['ok_good'] > 2 and c['ok_bad'] > 4 and c['forged'] == c['lost'] == 0 and delay == (0, 0)


@cocotb.test()
async def judge_sees_bad_firmware(dut):
    """A program that corrects one byte too late: good frames must be reported lost, none forged, and the chip raises its alarm."""
    late = lambda text: text.replace('big:    add r4, 14', 'big:    add r4, 15')
    c, _, alarms = await soak(dut, B.UI3_JUDGE | B.LISTEN_INSIDE | B.DAMAGE, 4000, patch=late)
    assert c['lost'] > 10 and c['ok_good'] == 0 and c['forged'] == 0 and alarms == [0]


@cocotb.test()
async def judge_sees_forgery(dut):
    """The judge's own note 'this one was good' is forced to 'damaged', so every good frame that comes back must count as forged."""
    note = dut.dut.core.judge.sent_good
    note.value = Force(0)
    c, _, alarms = await soak(dut, B.UI3_JUDGE | B.LISTEN_INSIDE, 3000)
    note.value = Release()
    assert c['forged'] > 10 and c['ok_good'] == 0 and alarms == []


@cocotb.test()
async def judge_sees_silence(dut):
    """The chip is not listening: every frame is missing."""
    c, _, _ = await soak(dut, B.LISTEN_INSIDE, 2500)
    assert c['missing'] > 10 and c['ok_good'] + c['ok_bad'] == 0


# ------------------------------------------------------------------------------------------------ the demos
@cocotb.test()
async def selftest_demo(dut):
    """demo.py selftest at the real 115200 baud. The memory check is shortened to the ID, it would take minutes here."""
    pc = await start(dut)

    @bridge
    def go():
        b = connect(pc)
        b.chip.check = lambda: [] if b.chip.read(2, 3) == [0x5353] else ['wrong ID']
        return demo.selftest(b, 40)
    assert await go()


@cocotb.test()
async def soak_demo(dut):
    """demo.py soak, with its seconds shortened to milliseconds, and the log it writes."""
    pc = await start(dut)
    demo.time = simulated_time(1000)

    @bridge
    def go(): return demo.soak(connect(pc), 5, csv='soak.csv', every=2)
    counts, ok = await go()
    dut._log.info(f'>> {counts}')
    assert ok and len(pathlib.Path('soak.csv').read_text().split()) == 4


@cocotb.test()
async def modbus_demo(dut):
    """demo.py modbus with two serial adapters, one on ui3 and one on uo2: five messages, every byte checked."""
    pc, got = await start(dut), []

    async def listen():
        while True:
            await FallingEdge(dut.modbus_out)
            await ns(MODBUS_BIT * 1.5)
            v = 0
            for i in range(9):
                v |= int(dut.modbus_out.value) << i
                await ns(MODBUS_BIT)
            assert int(dut.modbus_out.value) == 1 and bin(v).count('1') % 2 == 0, 'stop bit or parity'
            got.append(v & 255)

    class Serial:
        def __init__(self, port, baud, parity='N', timeout=None): assert (baud, parity) == (115200, 'E') and port in ('A', 'B')
        def reset_input_buffer(self): got.clear()

        @resume
        async def write(self, data):
            for b in data:
                for x in (0, *(b >> i & 1 for i in range(8)), bin(b).count('1') & 1, 1):
                    dut.ui.value = 0b11110 | x
                    await ns(MODBUS_BIT)

        @resume
        async def read(self, n):
            for _ in range(40):
                if len(got) >= n: break
                await ns(MODBUS_BIT * 4)
            data = bytes(got[:n])
            del got[:n]
            return data

    sys.modules['serial'] = types.SimpleNamespace(Serial=Serial)
    demo.time = simulated_time(20000)                # 50 ms becomes 1 ms, more than the 750 us of silence that end a message

    @bridge
    def go(): return demo.modbus(connect(pc), 'A', 'B')
    cocotb.start_soon(listen())
    assert await go()


@cocotb.test()
async def i2c_demo(dut):
    """demo.py i2c against a target with 256 registers at address 0x50 that only pulls the wire low."""
    pc = await start(dut)
    memory, rises = [i * 7 + 3 & 255 for i in range(256)], []

    async def target():
        phase = following = None
        n = shift = pointer = 0
        sda = scl = 1

        def low(on): dut.uio_low.value = 1 if on else 0
        while True:
            await dut.uio.value_change
            await Timer(1, 'ns')
            v = dut.uio.value
            if not v.is_resolvable: continue
            a, c = int(v) & 1, int(v) >> 1 & 1
            if c > scl: rises.append(get_sim_time('ns'))
            if scl and c and a != sda:               # START or STOP
                phase, n, shift = 'address' if sda else None, 0, 0
                low(0)
            elif c and not scl and phase:
                if n < 8 and phase != 'read': shift = shift << 1 | a
                if n == 8 and phase == 'read' and a: following = None
                n += 1
            elif scl and not c and phase:
                if n == 8:
                    if phase == 'address':
                        hit = shift >> 1 == 0x50
                        low(hit)
                        following = ('read' if shift & 1 else 'register') if hit else None
                    elif phase == 'register':
                        pointer, following = shift, 'write'
                        low(1)
                    elif phase == 'write':
                        memory[pointer] = shift
                        pointer += 1
                        low(1)
                    else:
                        pointer, following = pointer + 1, 'read'
                        low(0)
                elif n == 9:
                    phase, n, shift = following, 0, 0
                    low(phase == 'read' and not memory[pointer] >> 7 & 1)
                elif phase == 'read':
                    low(not memory[pointer] >> 7 - n & 1)
            sda, scl = a, c

    @bridge
    def go():
        b = connect(pc)
        b.load(demo.FIRMWARE / 'i2c_controller.s')
        return demo.i2c_scan(b, (0x3C, 0x50, 0x51)), demo.i2c_read(b, 0x50, 0x10, 4)
    cocotb.start_soon(target())
    found, data = await go()
    period = min(y - x for x, y in zip(rises, rises[1:]))
    dut._log.info(f'>> found {[hex(x) for x in found]}, registers {data.hex(" ")}, fastest clock {1e6 / period:.0f} kHz')
    assert found == [0x50] and data == bytes(memory[0x10:0x14]) and period > 2490


async def watch(dut, edges):
    """Collects what happens on the two cable pins."""
    while True:
        await First(dut.eth_p.value_change, dut.eth_n.value_change)
        await ReadOnly()
        edges.append((get_sim_time('ns'), int(dut.eth_p.value), int(dut.eth_n.value)))


def read_cable(edges):
    """The frames from their first address byte on, and the link pulses. A decoder of its own: it shares nothing with the chip."""
    bursts = [[edges[0]]]                            # separated by a microsecond without an edge
    for e in edges[1:]:
        if e[0] - bursts[-1][-1][0] > 1000: bursts.append([])
        bursts[-1].append(e)
    pulses, frames = [b for b in bursts if len(b) == 2 and b[0][1:] == (1, 0) and b[1][1:] == (0, 0)], []
    for b in (b for b in bursts if len(b) > 50):
        assert all(p != n for _, p, n in b[:-1]) and b[-1][1:] == (0, 0), 'the pair must be opposite, then idle'
        assert 250 <= b[-1][0] - b[-2][0] <= 500, 'end of frame'
        last, bits = None, []
        for t, v, _ in b[:-1]:                       # Manchester: the edge in the middle of each bit
            if last is None or t - last > 145: bits, last = [v], t
            elif t - last > 72:
                bits.append(v)
                last = t
        first = next(i for i in range(len(bits)) if bits[i:i + 8] == [1, 0, 1, 0, 1, 0, 1, 1]) + 8
        frames.append(bytes(sum(bits[k + j] << j for j in range(8)) for k in range(first, len(bits) - 7, 8)))
    assert len(pulses) + len(frames) == len(bursts), 'something else on the cable'
    return frames, pulses


def valid(frame): return zlib.crc32(frame[:-4]).to_bytes(4, 'little') == frame[-4:]


@cocotb.test()
async def ethernet_demo(dut):
    """demo.py ethernet: the chip sends a frame, rewrites it on the way out, and keeps the link alive between frames.
    A damaged frame stays damaged. Judged from the two cable pins, by zlib and scapy."""
    pc, edges = await start(dut), []
    f = demo.udp_frame(b'price = 0100, changed while it passed')
    p = Ether(f)
    header = p[IP].chksum
    del p[IP].chksum
    assert p[UDP].dport == 5000 and IP(bytes(p[IP])).chksum == header

    @bridge
    def go():
        b, words = connect(pc), []
        demo.ethernet_start(b, QUIET=1000)           # a link pulse after 0.27 ms of silence instead of 16
        for damage in (False, True):
            demo.ethernet_send(b, f, damage)
            words.append(b.chip.pop()[1])
        return words, b.chip.alarms()
    cocotb.start_soon(watch(dut, edges))
    status = await go()
    await Timer(1000, 'us')

    out, pulses = read_cable(edges)
    width = {round(b[1][0] - b[0][0]) for b in pulses}
    dut._log.info(f'>> {len(out)} frames, {len(pulses)} link pulses, {width} ns wide, status {status}')
    assert len(out) == 2 and len(pulses) >= 3 and width == {100} and status == ([0, 0], [])
    wrpcap('ethernet_demo.pcap', out, linktype=1)    # what a network port would see, for Wireshark
    dut._log.info(f'>> {out[0][42:-4]} valid {valid(out[0])}; the damaged one valid {valid(out[1])}')
    assert [valid(x) for x in out] == [True, False] and out[0][:-4] == f[:50] + b'0099' + f[54:]


@cocotb.test()
async def limit_demo(dut):
    """demo.py limit: of the orders on the cable, exactly those up to the limit are valid, and the chip reports the others."""
    pc, edges = await start(dut), []
    demo.time = simulated_time(10000)

    @bridge
    def go(): return demo.limit(connect(pc), .24)    # an order every 20 ms
    cocotb.start_soon(watch(dut, edges))
    assert await go()
    await Timer(100, 'us')
    out, _ = read_cable(edges)
    prices = {x[50:54].decode(): valid(x) for x in out}
    dut._log.info(f'>> {prices}')
    assert len(prices) == len(out) >= 10 and set(prices.values()) == {True, False}
    assert all(ok == (int(price) <= 99) for price, ok in prices.items())
