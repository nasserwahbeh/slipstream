"""Host port: memories, registers, refusals, live reload of one thread while another runs."""
import random
import cocotb
from bench import *

@cocotb.test()
async def host(dut):
    b = Bench(dut); b.ext[8] = 1; await b.up(); R = random.Random(5)
    assert await b.rd(2, 3) == [0x5353]
    d = [R.getrandbits(16) for _ in range(40)]
    await b.wr(1, 1000, d[:24]); assert await b.rd(1, 1000, 24) == d[:24]
    await b.wr(0, 100, d[:20]); assert await b.rd(0, 100, 20) == d[:20]; assert await b.rd(0, 107, 1) == [d[7]]
    await b.wr(2, 4, [1, 2, 3, 511]); await b.wr(2, 8, [0x3FFF, 0x2AAA, 0x1555, 7]); await b.wr(2, 12, [9])
    assert await b.rd(2, 4, 4) == [1, 2, 3, 511] and await b.rd(2, 8, 5) == [0x3FFF, 0x2AAA, 0x1555, 7, 9]
    assert (await b.rd(2, 0)) == [0] and (await b.rd(2, 1))[0] & 15 == 15
    # everything the specification does not name reads 0 and ignores writes
    before = await b.rd(2, 0, 20)
    for space, address, n in ((2, 13, 3), (2, 20, 12), (4, 0, 2), (5, 3, 2), (6, 16, 2), (7, 100, 2)):
        await b.wr(space, address, [0xFFFF] * n); assert await b.rd(space, address, n) == [0] * n
    assert await b.rd(2, 0, 20) == before
    # queues: four fit, the fifth is refused and flagged
    for v in (1, 2, 3, 4): await b.wr(3, 2, [v])
    assert (await b.rd(2, 2))[0] == 0b1011_0100 and not (await b.rd(2, 1))[0] >> 12 & 1
    await b.wr(3, 2, [5]); assert (await b.rd(2, 1))[0] >> 12 & 1; await b.wr(2, 1, [0x1000]); assert not (await b.rd(2, 1))[0] >> 12 & 1
    assert await b.rd(3, 0, 2) == [0, (await b.rd(3, 0, 2))[1]]          # empty host queue
    # one long read takes several entries: header, data, header, data, and an empty header
    await b.load('\n.thread 0\n mov r0, 1234\n push host, r0\n mov r0, 77\n push host, r0\n halt\n'); await b.clk(80)
    assert (await b.rd(3, 0, 5)) == [0x8002, 1234, 0x8001, 77, 0]
    # each thread's own pc
    await b.load(''.join(f'\n.thread {t}\n.org {100 * t + 7}\n nop\n halt\n' for t in range(4))); await b.clk(40)
    assert await b.rd(2, 16, 4) == [8, 108, 208, 308]

@cocotb.test()
async def reload(dut):
    """Thread 1 keeps a steady square wave, to the clock, while thread 0 is stopped, replaced and restarted twice."""
    b = Bench(dut); await b.up()
    await b.load('\n.pin o uo5\n.thread 1\n.org 64\n cfg phase,20\n cfg period,20\nl: pin.t o=~\n jmp l\n.thread 0\n.org 0\n halt\n', run=2)
    await b.clk(200); b.rec = []
    for k in (3, 9):
        p = assemble(f'\n.pin o uo2\nm: irq\n mov r0,{k}\n push host,r0\n pop r1\n add r1,r0\n push host,r1\n halt\n')
        await b.wr(0, 0, [h for w in p.words for h in (w & 0xFFFF, w >> 16)]); await b.wr(2, 0, [3])
        assert await b.pop(1) == [k]; assert (await b.rd(2, 1))[0] >> 4 & 1 and b.uo >> 1 & 1
        await b.wr(2, 1, [0x10]); await b.push(0, 100); assert await b.pop(1) == [100 + k]; assert b.uo >> 1 & 1 == 0
        assert (await b.rd(2, 0)) == [2]
    s = [x >> 11 & 1 for x in b.rec]; e = [i for i in range(1, len(s)) if s[i] != s[i - 1]]
    assert len(e) > 400 and {y - x for x, y in zip(e, e[1:])} == {20}
