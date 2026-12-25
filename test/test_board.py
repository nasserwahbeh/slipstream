# SPDX-License-Identifier: Apache-2.0
"""Runs the board driver against the simulated chip, so that only the wiring is new when a real chip arrives."""
import contextlib
import io
import re
import subprocess
import tempfile
from types import ModuleType, SimpleNamespace

import cocotb
from cocotb.task import bridge, resume
from cocotb.triggers import First, Timer, ValueChange

from bench import *
from test_more import OneWire

sys.path.insert(0, os.path.join(H, '..', 'sw', 'board'))
from slipstream import CLEAN, Slipstream

firmware = lambda name, **defs: assemble(pathlib.Path(FW, name + '.s').read_text(), defs)


def driver_on(b):
    """The board driver, talking to the simulated chip. For use inside a @bridge function."""
    @resume
    async def spi(data):
        if data[0] >> 7:
            await b.spi(data)
            return 0
        return await b.spi(data[:3], 8 * (len(data) - 3))

    def xfer(data):
        got = spi(data)
        return bytes(len(data)) if data[0] >> 7 else bytes(3) + got.to_bytes(len(data) - 3, 'big')

    return Slipstream(xfer)


@cocotb.test()
async def driver(dut):
    b = Bench(dut)
    await b.up()
    p = assemble(pathlib.Path(H, '..', 'sw', 'board', 'loopback.s').read_text(), {'P': 40, 'F': 0})

    @bridge
    def session():
        s = driver_on(b)
        assert s.read(2, 3) == [0x5353]
        s.write(1, 0, [1, 2, 3])
        assert s.read(1, 0, 3) == [1, 2, 3]
        s.load(p.words, p.entry)
        out = []
        for v in (0, 0x55, 0xFF, 0x81):
            s.push(0, v)
            out.append(s.pop())
        return out

    assert await session() == [(1, 0), (1, 0x55), (1, 0xFF), (1, 0x81)]


@cocotb.test()
async def bringup(dut):
    """sw/board/bringup.py itself, down to the single pin writes. Only Tiny Tapeout's library is replaced, by what its documentation says.
    It tests 64 words of each memory here; all 1024 take 1.8 million clocks (main() without an argument). They passed on 25 December 2026."""
    top = re.search(r'top_module: *"(\w+)"', pathlib.Path(H, '..', 'info.yaml').read_text(encoding='utf8'))[1]
    calls = []
    dut.ena.value, dut.rst_n.value, dut.ui_in.value = 1, 0, 0
    cocotb.start_soon(Clock(dut.clk, 16666, unit='ps').start())
    await FallingEdge(dut.clk)

    async def pads():                       # nothing is wired: a pad shows what the chip drives, or its pull-up
        while True:
            dut.uio_in.value = (I(dut.uio_out.value) | ~I(dut.uio_oe.value)) & 255
            await First(ValueChange(dut.uio_out), ValueChange(dut.uio_oe))

    @resume
    async def put(pin, v):
        pin.value = v
        await Timer(5 * 16666, unit='ps')   # SPI at 6 MHz, the fastest the spec allows. MicroPython is far slower

    cocotb.start_soon(pads())
    lib = ModuleType('ttboard.demoboard')
    lib.DemoBoard = SimpleNamespace(get=lambda: SimpleNamespace(
        shuttle=SimpleNamespace(**{top: SimpleNamespace(enable=lambda: calls.append(top))}),
        clock_project_PWM=calls.append,
        reset_project=lambda on: put(dut.rst_n, int(not on)),
        ui_in=type('Port', (), {'value': property(None, lambda _, v: put(dut.ui_in, v))})(),
        uo_out=type('Port', (), {'value': property(lambda _: I(dut.uo_out.value))})()))
    sys.modules.update({'ttboard': ModuleType('ttboard'), 'ttboard.demoboard': lib})
    from bringup import main

    @bridge
    def session():
        with tempfile.TemporaryDirectory() as d, contextlib.chdir(d), contextlib.redirect_stdout(io.StringIO()) as out:
            sw = pathlib.Path(H, '..', 'sw')
            subprocess.run([sys.executable, sw / 'ssasm.py', sw / 'board' / 'loopback.s', '-o', 'loopback.hex'], check=True)
            main(64)
        return out.getvalue().splitlines()

    assert await session() == ['self test: ID and both memories good', 'UART loopback through uio[0]: 52 of 52 bytes good']
    assert calls == [top, 60_000_000]


@cocotb.test()
async def clean_up_program(dut):
    """The words in the driver are the assembled clean.s, and a chip that does not answer gives an error, not a hang."""
    p = assemble(pathlib.Path(H, '..', 'sw', 'board', 'clean.s').read_text())
    assert tuple(p.words) == CLEAN and p.entry == {0: 0, 1: 16}
    try:
        Slipstream(lambda data: bytes(len(data))).clean()
    except OSError as e:
        assert 'SPI' in str(e)
    else:
        raise AssertionError('no error')


@cocotb.test()
async def alarms(dut):
    """A program gives up a frame half way. The driver reports the lane once; the next program starts without alarms."""
    b = Bench(dut)
    b.ext[8] = 1
    await b.up()
    quits = assemble(pathlib.Path(FW, 'eth_tail.s').read_text().replace('jz w1', 'cfg l0.cmd, 8'))

    @bridge
    def load():
        s = driver_on(b)
        s.load(quits.words, quits.entry)
        return s.alarms()

    @bridge
    def look():
        s = driver_on(b)
        return s.alarms(), s.alarms()

    assert await load() == []
    for _ in range(2):
        b.dev = [Wave(8, manchester_edges(bits_lsb(PRE + bytes(20)), b.n * TCK + 500))]
        await b.clk(2000)
        assert await look() == ([0], [])
    b.dev = [Wave(8, manchester_edges(bits_lsb(PRE + bytes(20)), b.n * TCK + 500))]
    await b.clk(2000)
    assert await load() == []


# What one program leaves behind must not reach the next one, although the chip is not reset in between.
@cocotb.test()
async def after_a_lane(dut):
    """The Ethernet rewriter drives uo2 from a lane; the UART that follows drives it from a thread."""
    b = Bench(dut)
    b.ext[8] = 1
    await b.up()
    lane, uart = firmware('eth_rewrite'), firmware('uart', P=40, F=0)

    @bridge
    def session():
        s = driver_on(b)
        s.load(lane.words, lane.entry)
        s.load(uart.words, uart.entry)
        s.push(0, 0x55)

    await session()
    b.rec = []
    await b.clk(1200)
    assert len({x >> 8 & 1 for x in b.rec}) == 2, 'uo2 never moves'


@cocotb.test()
async def after_open_drain(dut):
    """The I2C controller makes uio0 open drain; the next program wants to drive it high."""
    b = Bench(dut)
    b.pull = 0
    await b.up()
    i2c, high = firmware('i2c_controller'), assemble('.thread 0\n pin uio0=1\nx: jmp x\n')

    @bridge
    def session():
        s = driver_on(b)
        s.load(i2c.words, i2c.entry)
        s.load(high.words, high.entry)

    await session()
    await b.clk(50)
    assert int(dut.uio_oe.value) & 1 and int(dut.uio_out.value) & 1


@cocotb.test()
async def after_queued_words(dut):
    b = Bench(dut)
    await b.up()
    deaf, echo = assemble('x: jmp x\n'), assemble('x: pop r0\n push host, r0\n jmp x\n')

    @bridge
    def session():
        s = driver_on(b)
        s.load(deaf.words, deaf.entry)
        s.push(0, 0x1111)
        s.push(0, 0x2222)
        s.load(echo.words, echo.entry)
        s.push(0, 7)
        return s.pop()

    assert await session() == (0, 7)


@cocotb.test()
async def after_used_registers(dut):
    """A program that leaves r3 = 3, then the 1-Wire controller: the device answers only if all 8 bits of the command arrive."""
    b = Bench(dut)
    b.ext[0] = None
    await b.up()
    first, onewire = assemble(' mov r3, 3\n halt\n'), firmware('onewire')
    device = OneWire(b'\x28\xff\x00\xa5\x11')
    b.dev = [device]

    @bridge
    def session():
        s = driver_on(b)
        s.load(first.words, first.entry)
        s.load(onewire.words, onewire.entry)
        s.push(0, 0x200)
        presence = s.pop()[1]
        s.push(0, 0x33)
        return presence, s.pop()[1]

    assert await session() == (0, 0x33) and device.tx
