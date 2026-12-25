# Playground

[`index.html`](index.html) runs the chip in a browser: the Verilog in `src/`, unchanged, compiled to WebAssembly. It is one file. It needs no server and asks no other site, so it works from the disk and from GitHub Pages.

- **Change a frame in flight.** An Ethernet frame passes through the chip while `firmware/eth_rewrite.s` writes another price into it. You can choose the price, damage the frame on its way in, or load a faulty program and see the alarm.
- **Write your own program.** An editor with the programs of `firmware/` and `heldout/`. The page assembles the text, loads it through the SPI port as `sw/board/slipstream.py` does, and shows the pins and the words that come back.

This is a simulation. Pins are 0 or 1 and the clock is exact. Voltages, slopes, noise and clock errors are not modelled. It simulates about 1.5 million clocks per second; the chip is designed for 60 million.

## Build

```
web/build.sh
```

Run it after a change to `src/`, to `web/` or to a program in the menu; it takes a minute and ends with the test. It needs Linux with git, Python 3, Verilator and Icarus Verilog (all but git are in the OSS CAD Suite). The first time it installs Emscripten 7.0.5 into `$EMSDK`, default `~/asic/emsdk` (1.6 GB). The same tools give the same file, byte for byte.

## Test

`node web/test.mjs` takes the simulation out of `index.html` and checks:

| What | Against what |
|---|---|
| The file | It is what these sources and the Verilog in `src/` give; no links to other sites |
| Assembler | `sw/ssasm.py`: every `.s` file here, 3000 random programs and 10000 with one random change give the same words and entry points, or are refused at the same line for the same reason |
| Simulation | Icarus Verilog: five runs, all 24 output bits, two or more times in every clock. A sixth run with half a bit inverted must not match |
| Menu | The words and pins of every program, some read by functions that the page does not use |
| Part 1 | Bytes, checksums (zlib), alarm and delay, for the four switch positions with ten random power-ups each |

## Files

| File | Contents |
|---|---|
| `sim.cpp` | The Verilated chip and its board: clock, reset, wires, signals from outside, SPI host, recording |
| `chip.js` | Starts the WebAssembly; the driver, same steps as `sw/board/slipstream.py` |
| `asm.js` | The assembler, ported from `sw/ssasm.py` |
| `signals.js`, `outside.js` | Writing and reading signals; what can be connected to the chip |
| `programs.js`, `pulses.s` | The menu and how its programs are run; a first program |
| `scope.js`, `page.js`, `page.html` | Waveforms and the page |
| `pack.mjs`, `build.sh` | Make `index.html` |
| `test.mjs`, `cases.py`, `replay.v` | The test, its assembler cases, its bench for Icarus Verilog |

These files are under Apache-2.0, like the memory models from IHP. `index.html` also contains Verilator's runtime (LGPL-3.0 or Artistic-2.0) and Emscripten's system libraries (MIT and Apache-2.0 with LLVM exceptions).
