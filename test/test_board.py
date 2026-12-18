"""Runs the board driver against the simulated chip, so that only the wiring is new when a real chip arrives."""
import cocotb
from cocotb.task import bridge, resume
from bench import *
sys.path.insert(0, os.path.join(H, '..', 'sw', 'board'))
from slipstream import Slipstream

@cocotb.test()
async def driver(dut):
    b = Bench(dut); await b.up()
    @resume
    async def spi(data): return (await b.spi(data[:3], 8 * (len(data) - 3)) if not data[0] >> 7 else await b.spi(data)) if len(data) > 3 or data[0] >> 7 else 0
    def xfer(data):
        v = spi(data); n = len(data) - 3
        return bytes(3) + v.to_bytes(n, 'big') if not data[0] >> 7 else bytes(len(data))
    p = assemble(pathlib.Path(H, '..', 'sw', 'board', 'loopback.s').read_text(), {'P': 40, 'F': 0})
    @bridge
    def session():
        s = Slipstream(xfer); assert s.read(2, 3) == [0x5353]
        s.write(1, 0, [1, 2, 3]); assert s.read(1, 0, 3) == [1, 2, 3]
        s.load(p.words, {0: 0, 1: 12}); out = []
        for v in (0, 0x55, 0xFF, 0x81): s.push(0, v); out.append(s.pop())
        return out
    assert await session() == [(1, 0), (1, 0x55), (1, 0xFF), (1, 0x81)]
