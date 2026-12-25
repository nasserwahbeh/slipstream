# SPDX-License-Identifier: Apache-2.0
"""What happens when something goes wrong or arrives at a bad moment: host accesses that cannot be served, races at the host port,
pins shared by threads and lanes, programs replaced while a frame passes, frames that run dry, messages sent back to back."""
import random
from itertools import pairwise

import cocotb
from cocotb.triggers import Timer

from bench import *
from test_eth import fcs_ok, frame, play
from test_proto import crc16, uart_decode, uart_wave

SPIN = ''.join(f'\n.thread {t}\n.org {64 * t}\nl{t}: nop\n jmp l{t}\n' for t in range(4))
CLEAR = [0x1000]                                       # written to status: clears the refused flag
random_bytes = lambda r, n: bytes(r.randrange(256) for _ in range(n))


async def refused(b): return (await b.rd(2, 1))[0] >> 12 & 1
async def alarms(b): return (await b.rd(2, 1))[0] >> 13 & 3
def memory(dut): return dut.user_project.core.imem.sram.i_SRAM_1P_behavioral_bm_bist.memory
def toggles(rec, pin): return sum(x >> pin & 1 != y >> pin & 1 for x, y in pairwise(rec))
def words(p): return [h for w in p.words for h in (w & 0xFFFF, w >> 16)]


async def raw_bits(b, bits, then_high=8, early=0):
    """An SPI transfer that may stop after any bit. early: chip select rises this many clocks after the last rising edge of the clock."""
    b.ui &= ~4
    await b.clk(4)
    for i, c in enumerate(bits):
        b.ui = b.ui & ~3 | (c == '1') << 1
        await b.clk(4)
        b.ui |= 1
        if early and i == len(bits) - 1:
            await b.clk(early)
            b.ui |= 4
        await b.clk(4)
        b.ui &= ~1
    await b.clk(4)
    b.ui |= 4
    await b.clk(then_high)


# ------------------------------------------------------------------------------------------------ host port
@cocotb.test()
async def program_write_refused(dut):
    """With all four threads running no slot is free for a program write. It must be refused and reported, not left waiting:
    a write that waits would land later, at whatever address the host uses next."""
    b = Bench(dut)
    await b.up()
    await b.load(SPIN)
    word0 = int(memory(dut)[0].value)
    new = [x for i in range(4) for x in (0x1000 + i, 0xF000)]
    await b.wr(0, 2 * 192, new)
    assert await refused(b)
    await b.wr(2, 1, CLEAR)
    await b.wr(2, 0, [0b0111])                          # stop thread 3 and write again
    await b.clk(20)
    assert int(memory(dut)[0].value) == word0
    await b.wr(0, 2 * 192, new)
    await b.wr(2, 0, [0b1111])
    await b.clk(50)
    assert not await refused(b)
    assert int(memory(dut)[0].value) == word0
    assert [int(memory(dut)[192 + i].value) for i in range(4)] == [0xF0001000 + i for i in range(4)]


@cocotb.test()
async def program_read_unserved(dut):
    b = Bench(dut)
    await b.up()
    await b.wr(0, 200, [0x1111, 0x2222])
    await b.load(SPIN)
    await b.wr(2, 1, CLEAR)
    r = await b.rd(0, 200, 1)
    assert await refused(b) or r == [0x1111]


@cocotb.test()
async def push_race(dut):
    """The host and a thread fill the last place of a queue at the same moment, at every offset. A lost word is reported."""
    b = Bench(dut)
    b.ext[0] = 1
    await b.up()
    core, lost = dut.user_project.core, 0
    for offset in range(24):
        dut.rst_n.value = 0
        await b.clk(3)
        dut.rst_n.value = 1
        b.ext[0] = 1
        await b.clk(5)
        await b.load('\n.thread 1\n mov r0, 0x77\n wait uio0, 0\n push t2, r0\n halt\n')
        for v in (1, 2, 3): await b.wr(3, 2, [v])
        b.ui &= ~4
        await b.clk(4)
        for i, c in enumerate(f'{0x8000 | 3 << 12 | 2:016b}{0x5555:016b}'):
            b.ui = b.ui & ~3 | (c == '1') << 1
            await b.clk(4)
            if i == 31:
                b.ext[0] = 0
                await b.clk(offset)                     # the thread pushes 7 to 10 clocks after this
            b.ui |= 1
            await b.clk(4)
            b.ui &= ~1
        await b.clk(4)
        b.ui |= 4
        await b.clk(60)
        n, r = int(core.qn[2].value), int(core.qr[2].value)
        gone = 0x5555 not in [int(core.q[8 + (r + i) % 4].value) for i in range(n)]
        lost += gone
        assert await refused(b) == gone, offset
    assert 0 < lost < 24


@cocotb.test()
async def broken_off_transfers(dut):
    """Chip select rises after every possible number of clocks: nothing half done, nothing lost, the next access works."""
    b = Bench(dut)
    await b.up()
    await b.load('\n.thread 0\n mov r0, 0x1234\n push host, r0\n halt\n')
    await b.clk(60)
    await b.wr(1, 5, [0xAAAA, 0xBBBB])
    for n in range(32):
        await raw_bits(b, f'{0x8000 | 1 << 12 | 5:016b}{0x1111:016b}'[:n])
        assert await b.rd(1, 5, 2) == [0xAAAA, 0xBBBB], n
    for n in range(41):
        await raw_bits(b, (f'{3 << 12:016b}' + '0' * 40)[:n])
        assert int(dut.user_project.core.on.value) == 1, f'queue entry lost after {n} bits'
    assert await b.rd(3, 0, 2) == [0x8001, 0x1234]
    assert int(dut.user_project.core.on.value) == 0


@cocotb.test()
async def short_chip_select_pause(dut):
    b = Bench(dut)
    await b.up()
    for pause in (1, 2, 3, 4):
        for v in (0x1234, 0xABCD): await raw_bits(b, f'{0x9000 | 7:016b}{v:016b}', then_high=pause)
        assert await b.rd(1, 7, 1) == [0xABCD], pause


@cocotb.test()
async def chip_select_rises_early(dut):
    """Chip select rises 1 to 8 clocks after the last bit of a write is clocked in. The last word still lands, in every space."""
    b = Bench(dut)
    await b.up()
    await b.load('\n.thread 1\nl: pop r0\n push host, r0\n jmp l\n')
    for early in range(1, 9):
        for space, address in ((0, 300), (1, 9), (2, 10)):
            new = [0x1200 | early << 4 | space, 0x2D00 | early << 4 | space]
            await raw_bits(b, ''.join(f'{x:016b}' for x in [0x8000 | space << 12 | address, *new]), early=early)
            assert await b.rd(space, address, 2) == new, (early, space)
        await raw_bits(b, f'{0x8000 | 3 << 12 | 1:016b}{early:016b}', early=early)
        assert await b.pop(1) == [early]
    assert not await refused(b)


# --------------------------------------------------------------------------------------------- threads and pins
@cocotb.test()
async def quiet_reset(dut):
    """No pad is driven and no output is high during reset, before the first clock, and after it until a program runs."""
    dut.ena.value, dut.rst_n.value, dut.ui_in.value, dut.uio_in.value = 1, 0, 4, 0xFF
    await Timer(5, 'ns')
    assert int(dut.uio_oe.value) == 0 and int(dut.uo_out.value) == 0
    cocotb.start_soon(Clock(dut.clk, 16666, unit='ps').start())
    await ClockCycles(dut.clk, 4)
    await Timer(3, 'ns')
    dut.rst_n.value = 1
    for _ in range(30):
        await RisingEdge(dut.clk)
        assert int(dut.uio_oe.value) == 0 and int(dut.uo_out.value) == 0


@cocotb.test()
async def stop_cancels_armed_action(dut):
    """A thread is stopped while a pin action waits for an edge. When the edge comes, the pin stays."""
    b = Bench(dut)
    b.ext[8] = 0
    await b.up()
    await b.load('\n.thread 0\n cfg evt, 8\n pin.e uo2=1\nx: jmp x\n')
    await b.clk(50)
    await b.wr(2, 0, [0])
    b.ext[8] = 1
    await b.clk(500)
    assert b.uo >> 2 & 1 == 0


@cocotb.test()
async def lane_and_thread_share_a_pin(dut):
    """uo2 is low from a thread, high once an idle lane takes it, stays high when the thread writes, and is the thread's again after."""
    b = Bench(dut)
    await b.up()
    step = ' push host, r0\n pop r1\n'
    await b.load(f'\n.thread 0\n pin uo2=0\n cfg l0.pins, 8<<4\n cfg l0.per, 6\n{step} cfg l0.mode, 0x41\n{step} pin uo2=0\n{step} cfg l0.mode, 0\n{step} halt\n')
    seen = []
    for _ in range(4):
        await b.pop(1)
        await b.clk(20)
        seen.append(b.uo >> 2 & 1)
        await b.push(0, 0)
    assert seen == [0, 1, 1, 0]


@cocotb.test()
async def first_use_of_a_lane(dut):
    """Right after reset two lanes take over pins that are high. The pins do not drop, not even for a clock."""
    b = Bench(dut)
    await b.up()
    setup = ''.join(f' cfg l{i}.pins, {8 + i}<<4\n cfg l{i}.per, 6\n cfg l{i}.mode, 0x41\n' for i in (0, 1))
    await b.load(f'\n.thread 0\n pin uo2=1, uo3=1\n push host, r0\n pop r1\n{setup}x: jmp x\n')
    await b.pop(1)
    await b.clk(20)
    b.rec = []
    await b.push(0, 0)
    await b.clk(100)
    assert {x >> 8 & 3 for x in b.rec} == {3} and (await b.rd(2, 0)) == [1]


@cocotb.test()
async def lane_keeps_to_its_mask(dut):
    """A lane is told to drive uo3, which its owner's pin mask does not hold, and two pins that do not exist."""
    b = Bench(dut)
    await b.up()
    for p in (9, 14, 15):
        await b.load(f'\n.thread 0\n cfg l0.mode, 0\n cfg l0.pins, {p}<<4\n cfg l0.per, 6\n cfg l0.mode, 0x41\nx: jmp x\n', mask=[0x0100, 0, 0, 0])
        await b.clk(60)
        assert b.uo >> 2 == 0 and int(dut.uio_oe.value) == 0, p


CONDITIONS = ['jrx0', 'jrx1', 'jact0', 'jact1', 'jtx0', 'jtx1']
READS = [f'l{n}.{r}' for n in (0, 1) for r in ('stat', 'ipos', 'opos', 'rl', 'rh', 'sl', 'sh')]


def ask(name, at):
    """Everything a lane can tell a program: the jump conditions as bits of one word, then its registers, stored from address `at`."""
    jumps = ''.join(f' {c} {name}y{i}\n jmp {name}n{i}\n{name}y{i}: or r1, {1 << i}\n{name}n{i}: nop\n' for i, c in enumerate(CONDITIONS))
    reads = ''.join(f' get r2, {r}\n st [r6+{at + 1 + i}], r2\n' for i, r in enumerate(READS))
    return f' mov r1, 0\n{jumps} st [r6+{at}], r1\n{reads}'


@cocotb.test()
async def lanes_answer_only_their_owner(dut):
    """Thread 0 owns both lanes, thread 2 none. Both ask for all a lane can tell, before the lanes are used and while each has a frame
    in progress, a byte received and room for the next. Thread 2 learns nothing, waits for nothing and changes nothing."""
    b = Bench(dut)
    await b.up()
    lane = lambda n: f' cfg l{n}.pins, {8 + n}<<4\n cfg l{n}.per, 60\n cfg l{n}.mode, 0x73|8<<10\n lput {n}, r5\n lput {n}, r5\n'
    await b.load(f"""
.thread 0
        mov r6, 0
        mov r5, 0xA5
{ask('a', 0)}
        push t2, r0
{lane(0)}{lane(1)}
one:    jrx1 two
        jmp one
two:    push t2, r0
{ask('b', 16)}
        push host, r0
        halt
.thread 2
        mov r6, 0
        mov r5, 0xFF
        pop r0
{ask('c', 32)}
        pop r0
{ask('d', 48)}
        lget r3, 0
        st [r6+63], r3
        lget r3, 1
        st [r6+64], r3
{' lput 0, r5' + chr(10)}{' lput 1, r5' + chr(10)}{' lput 0, r5' + chr(10)}{' lput 1, r5' + chr(10)}
        push host, r0
        halt
""")
    b.rec = []
    await b.pop(2)
    await b.clk(1500)
    m = await b.rd(1, 0, 65)
    assert m[0] == 0b110000 and m[16] == 0b111111, [bin(m[0]), bin(m[16])]
    assert m[17] & 1 and m[24] & 1 and m[18] >= 8 and m[25] >= 8                   # active, and at least a byte in
    assert m[32:63] == [0] * 31 and m[63:65] == [0x8000] * 2, [hex(x) for x in m[32:65]]
    for pin in (8, 9): assert [c for c, *_ in uart_decode([x >> pin & 1 for x in b.rec], bit=60)] == [0xA5] * 2


# ------------------------------------------------------------------------------------------- lanes, in passing
@cocotb.test()
async def program_replaced_mid_frame(dut):
    """The host replaces one Ethernet rewriter by another in the middle of a frame. The following frames are edited and valid."""
    b = Bench(dut)
    b.ext[8] = 1
    await b.up()
    await b.load('eth_rewrite')
    r, new = random.Random(3), assemble(pathlib.Path(FW, 'eth_tail.s').read_text())
    b.dev.append(Wave(8, manchester_edges(bits_lsb(PRE + frame(random_bytes(r, 900))), b.n * TCK + 500)))
    await b.wr(2, 0, [0])
    await b.wr(0, 0, words(new))
    await b.wr(2, 4, [new.entry[0]])
    await b.wr(2, 0, [1])
    await b.clk(6000)
    b.dev.pop()
    assert await alarms(b) == 1                         # the frame that was cut
    await b.wr(2, 1, [0x2000])
    got, *_ = await play(b, [frame(random_bytes(r, n)) for n in (60, 200, 90)])
    assert [fcs_ok(g) and g[20] == 0x5A for g in got] == [True] * 3 and await alarms(b) == 0


@cocotb.test()
async def frame_runs_dry(dut):
    """Tail mode sends at the chip's own rate. A sender 4000 ppm slow empties the buffer: that frame is cut and reported,
    the next ones are untouched by it."""
    b = Bench(dut)
    b.ext[8] = 1
    await b.up()
    await b.load('eth_tail')
    r = random.Random(3)
    got, *_ = await play(b, [frame(random_bytes(r, 1400))], ppm=4000)
    assert not any(fcs_ok(g) for g in got)
    assert (await b.pop(1))[0] & 0x20 and await alarms(b) == 1
    got, *_ = await play(b, [frame(random_bytes(r, n)) for n in (60, 200, 90)])
    assert [fcs_ok(g) and g[20] == 0x5A for g in got] == [True] * 3


def on_lane_1(source): return source.replace('l0.', 'l1.').replace('lget r0, 0', 'lget r0, 1').replace('jact0', 'jact1').replace('jrx0', 'jrx1')
def changed(a, b): return {i for i, (x, y) in enumerate(zip(a, b)) if x != y}


async def passes(dut, source, sent, before_after, flags, alarm):
    """One frame through a program. before_after: is it valid when it comes in and when it leaves? The program clears its own flags
    after each frame; the alarm must stay until the host clears it, and nothing else may clear it."""
    b = Bench(dut)
    b.ext[8] = 1
    await b.up()
    await b.load('\n' + source)
    got, *_ = await play(b, [sent])
    assert (fcs_ok(sent), fcs_ok(got[0])) == before_after
    if flags is not None: assert await b.pop(1) == [flags]
    pin = lambda: b.uo >> 1 & 1
    assert await alarms(b) == alarm and pin() == (alarm > 0)
    await b.wr(2, 1, [0x7FFF & ~(alarm << 13)])
    assert await alarms(b) == alarm and pin() == (alarm > 0)
    await b.wr(2, 1, [alarm << 13])
    assert await alarms(b) == 0 and pin() == 0
    return got[0]


# The Ethernet rewriter, right and with one instruction wrong. Two of the mistakes are dangerous: the frame leaves valid.
RIGHT = pathlib.Path(FW, 'eth_rewrite.s').read_text()
MISPLACED = RIGHT.replace('big:    add r4, 14', 'big:    nop')              # pays the correction 14 bytes too early
UNPAID = RIGHT.replace('        cfg l0.fpos, r4', '        nop')
QUITS = RIGHT.replace('        cfg l0.edat, 0xFF00 | V3', '        cfg l0.cmd, 8')
GOOD = frame(bytes(range(100, 140)))
assert len({RIGHT, MISPLACED, UNPAID, QUITS}) == 4


@cocotb.test()
async def promise_kept(dut):
    got = await passes(dut, RIGHT, GOOD, (True, True), 0, 0)
    assert changed(GOOD, got) <= {50, 51, 52, 53} | set(range(len(GOOD) - 4, len(GOOD)))


@cocotb.test()
async def alarm_misplaced(dut):
    """Valid, and wrong in four bytes that nobody named: a receiver cannot notice, the alarm does."""
    got = await passes(dut, MISPLACED, GOOD, (True, True), 0x40, 1)
    assert changed(GOOD, got) - {50, 51, 52, 53} - set(range(len(GOOD) - 4, len(GOOD)))


@cocotb.test()
async def alarm_lane_1(dut):
    await passes(dut, on_lane_1(MISPLACED), GOOD, (True, True), 0x40, 2)


@cocotb.test()
async def alarm_unpaid(dut):
    """A frame damaged in a byte that the program overwrites with the right value: without the correction it leaves valid."""
    damaged = bytearray(frame(GOOD[42:50] + bytes([0xDE, 0xAD, 0xBE, 0xEF]) + GOOD[54:-4]))
    damaged[51] ^= 0x10
    await passes(dut, UNPAID, bytes(damaged), (False, True), 8, 1)


@cocotb.test()
async def alarm_frame_given_up(dut):
    await passes(dut, QUITS, GOOD, (True, False), None, 1)


@cocotb.test()
async def edit_behind_the_end(dut):
    """An edit for a byte the frame does not have: the frame passes unchanged, and the status says LATE once it has left."""
    b = Bench(dut)
    b.ext[8] = 1
    await b.up()
    await b.load('''
.thread 0
        cfg l0.pins, 8|8<<4
        cfg l0.per, 6
        cfg l0.sof, 0xFFAB
        cfg l0.polyl, 0x1DB7
        cfg l0.polyh, 0x04C1
        cfg l0.width, 32
        cfg l0.mode, 0x61
        cfg l0.epos, 500*8
        cfg l0.edat, 0xFF00
frame:  lget r0, 0
        tst r0, 0x8000
        jz frame
leave:  jact0 leave
        get r0, l0.stat
        push host, r0
        cfg l0.cmd, 2
        jmp frame
''')
    sent = [frame(bytes(range(40)))] * 2
    got, *_ = await play(b, sent)
    assert got == sent and await b.pop(2) == [2, 0]


@cocotb.test()
async def break_passes_through(dut):
    """A LIN frame through a lane in follow mode: 13 bit times low, then sync, identifier and data."""
    b = Bench(dut)
    b.ext[8] = 1
    await b.up()
    await b.load('\n.thread 0\n cfg l0.pins, 8|8<<4\n cfg l0.per, 60\n cfg l0.gap, 600\n cfg l0.mode, 0x43|8<<10\nx: jmp x\n')
    bit, data = 60 * TCK, bytes([0x55, 0xA3, 0x12, 0xFF, 0x00])
    start = b.n * TCK + 3000
    rest, end = uart_wave(8, data, start + 14 * bit, bit=bit)
    b.dev = [Wave(8, [(start, 0), (start + 13 * bit, 1)] + rest.e)]
    await b.clk(100)
    b.rec = []
    await b.clk(int((end - b.n * TCK) / TCK) + 800)
    line = [x >> 8 & 1 for x in b.rec]
    low = line.index(0)
    high = line.index(1, low)
    assert abs((high - low) / 60 - 12.5) < 0.1          # half a bit shorter: characters are sampled in the middle of their start bit
    assert uart_decode(line[high:], bit=60) == [(c, True, True) for c in data]


MESSAGES = {  # one push per word, or one SPI burst; 0x100 ends a message and appends its CRC
    'two of one byte': [[0x11, 0x100, 0x22, 0x100]],
    'three bytes, then two': [[0x11, 0x03, 0x05, 0x100, 0x22, 0x05, 0x100]],
    'a burst, then five bytes': [(0x11, 0x83, 0x02, 0x100), [0x11, 0x03, 0x02, 0x00, 0x2A, 0x100]],
}
@cocotb.test()
async def messages_back_to_back(dut):
    """Messages handed to the lane faster than it can send them stay apart, each with its own CRC."""
    b = Bench(dut)
    b.ext[8] = 1
    await b.up()
    await b.load('uart_lane', lown=0b0100, PER=130, FRAC=0)
    for name, parts in MESSAGES.items():
        b.rec, want, message = [], b'', b''
        for part in parts:
            if isinstance(part, tuple): await b.wr(3, 0, part)
            else: await b.push(0, *part)
            for v in part:
                if v < 0x100: message += bytes([v])
                else: want, message = want + message + crc16(message), b''
        await b.until(lambda: len(b.rec) > 130 * 11 * (len(want) + 2), 200000)
        assert bytes(c for c, _, _ in uart_decode([x >> 8 & 1 for x in b.rec], par=True, bit=130)) == want, name


@cocotb.test()
async def crc_that_fills_no_whole_byte(dut):
    """CRC-15 behind 8-bit characters: 15 check bits and one filler, then the line rests and the thread goes on."""
    b = Bench(dut)
    await b.up()
    await b.load('''
.thread 0
        cfg l0.pins, 8<<4
        cfg l0.per, 60
        cfg l0.width, 15
        cfg l0.polyh, 0x4599<<1
        cfg l0.mode, 1|2|0x10|0x40|8<<10
        mov r0, 0x31
        lput 0, r0
        lput 0, r0
        lput 0, r0
        cfg l0.cmd, 1
wait:   jact0 wait
        push host, r0
        halt
''')
    b.rec = []
    assert await b.pop(1) == [0x31]
    await b.clk(6000)
    crc = 0
    for bit in bits_lsb(b'\x31' * 3): crc = (crc << 1 ^ (0x4599 if crc >> 14 ^ bit else 0)) & 0x7FFF
    check = to_bytes([crc >> 14 - i & 1 for i in range(15)] + [0])
    assert [c for c, _, _ in uart_decode([x >> 8 & 1 for x in b.rec], bit=60)] == list(b'\x31' * 3 + check)
    assert toggles(b.rec[-5000:], 8) == 0

