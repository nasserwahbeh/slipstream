// SPDX-License-Identifier: Apache-2.0
// Starts the WebAssembly chip and talks to it the way a computer talks to the real one: over its SPI port.
// The driver functions are those of sw/board/slipstream.py, in the same order.

export const CLOCK = 60e6, US = 60;                                 // Hz, clocks in a microsecond
export const INPUT = { uio0: 0, uio1: 1, uio2: 2, uio3: 3, uio4: 4, uio5: 5, uio6: 6, uio7: 7, ui3: 8, ui4: 9, ui5: 10, ui6: 11, ui7: 12 };
export const OUTPUT = { uio0: 0, uio1: 1, uio2: 2, uio3: 3, uio4: 4, uio5: 5, uio6: 6, uio7: 7, uo2: 8, uo3: 9, uo4: 10, uo5: 11, uo6: 12, uo7: 13 };
// where a pin is in the recorded words
export const TRACE_BIT = { uio0: 0, uio1: 1, uio2: 2, uio3: 3, uio4: 4, uio5: 5, uio6: 6, uio7: 7, uo1: 9, uo2: 10, uo3: 11, uo4: 12,
  uo5: 13, uo6: 14, uo7: 15, ui3: 16, ui4: 17, ui5: 18, ui6: 19, ui7: 20 };

const HALF = 5;                                                     // clocks per half period of SCK: 6 MHz
// sw/board/clean.s, assembled. Thread 0 starts at 0, the others at 16.
export const CLEAN = [0xD742000A, 0xD4020000, 0xDB42000A, 0xD8020000, 0xD742000A, 0xD4020000, 0xDB42000A, 0xD8020000,
  0xD1020000, 0x0038F000, 0x00B9F000, 0x013AF000, 0x01BBF000, 0x020C9000, 0x028D9000, 0x030E9000,
  0x30020000, 0x32020000, 0x34020000, 0x36020000, 0x38020000, 0x3A020000, 0x3C020000, 0x3E020000,
  0x4800001A, 0xF1000000, 0xA0000000, 0x40000018];
const ALL_PINS = [0x3FFF, 0x3FFF, 0x3FFF, 0x3FFF];

export async function startChip(bytes) {
  let api, device = null;
  const view = () => new DataView(api.memory.buffer);
  const zeros = (...at) => { for (const a of at) view().setUint32(a, 0, true); return 0; };
  const { instance } = await WebAssembly.instantiate(bytes, {
    env: { device: (clock, pins) => device.step(clock, pins >>> 0), emscripten_notify_memory_growth() {}, __syscall_dup3: () => -1 },
    wasi_snapshot_preview1: {
      proc_exit(code) { throw new Error(`the simulation stopped with code ${code}`); },
      clock_time_get: (id, precision, at) => zeros(at, at + 4), environ_sizes_get: zeros, environ_get: () => 0,
      fd_close: () => 0, fd_read: () => 8, fd_seek: () => 8, fd_fdstat_get: () => 8,
      fd_write(fd, list, count, done) {                             // a message from Verilator's runtime
        let text = '', total = 0;
        for (let i = 0; i < count; i++) {
          const at = view().getUint32(list + 8 * i, true), length = view().getUint32(list + 8 * i + 4, true);
          text += new TextDecoder().decode(new Uint8Array(api.memory.buffer, at, length));
          total += length;
        }
        view().setUint32(done, total, true);
        console.error(text);
        return 0;
      },
    },
  });
  api = instance.exports;
  api._initialize();
  return new Chip(api, (d) => { device = d; api.set_device(d ? 1 : 0); });
}

export class Chip {
  constructor(api, setDevice) { this.api = api; this.setDevice = setDevice; }

  // SHA-256 of the Verilog it was made from: project.v, ss_core.v, ss_host.v, ss_lane.v, ss_mem.v, one after another
  get verilog() { return String.fromCharCode(...new Uint8Array(this.api.memory.buffer, this.api.verilog(), 64)); }

  // ---- the board around the chip
  powerUp(seed = 1) { this.api.power_up(seed); }
  get clocks() { return this.api.clocks(); }
  run(clocks) { this.api.run(clocks); }
  pullUps(mask) { this.api.set_pull(mask); }
  connect(output, input) { this.api.set_wire(INPUT[input], OUTPUT[output]); }
  // Signals from outside, {input: [[t, level] ...]}. t in clocks since power-up, may be a fraction. Level 1, 0 or -1: nobody drives.
  play(signals) {
    const edges = Object.entries(signals).flatMap(([input, list]) => list.map(([t, level]) => [t, INPUT[input], level]));
    for (const e of edges.sort((a, b) => a[0] - b[0])) this.api.add_edge(...e);
  }

  record() { this.api.record(1); }
  // Pairs of clock and pins, one for every change since record()
  trace() { return new Uint32Array(this.api.memory.buffer, this.api.trace_data(), this.api.trace_size()).slice(); }
  pin(name) { return this.api.pin_levels() >> TRACE_BIT[name] & 1; }
  get traceFull() { return this.api.trace_full() === 1; }
  logSteps(on) { this.api.log_steps(on ? 1 : 0); }
  steps() { return new Uint32Array(this.api.memory.buffer, this.api.step_data(), this.api.step_count()).slice(); }

  // ---- the driver
  xfer(data) {
    const at = this.api.spi_buffer(), io = () => new Uint8Array(this.api.memory.buffer, at, data.length);
    io().set(data);
    this.api.spi(data.length, HALF);
    return io().slice();
  }

  write(space, addr, words) {
    const w = 0x8000 | space << 12 | addr, b = [w >> 8, w & 255];
    for (const v of words) b.push(v >> 8 & 255, v & 255);
    this.xfer(b);
  }

  read(space, addr, n = 1) {
    const w = space << 12 | addr, r = this.xfer([w >> 8, w & 255, 0, ...new Array(2 * n).fill(0)]).slice(3);
    return Array.from({ length: n }, (_, i) => r[2 * i] << 8 | r[2 * i + 1]);
  }

  // startedAt: the clock at which the last bit of this write arrives
  runThreads(mask) { this.write(2, 0, [mask]); this.startedAt = this.clocks - 4 * HALF; }

  // Undo what a previous program left behind: running lanes, open-drain pins, driven pins, queued words, r0-r7.
  clean(tries = 1000) {
    this.start(CLEAN, { 0: 0, 1: 16, 2: 16, 3: 16 }, ALL_PINS, 0);
    let i = 0;
    while ((this.read(2, 1)[0] & 15) !== 15) if (++i === tries) throw new Error('the clean-up program does not end');
    for (i = 0; i < 8 && this.read(3, 0, 2)[0] >> 15; i++);          // what the host queue can hold
    this.write(2, 1, [0x7010]);                                     // clear the interrupt, the refused flag and the alarms
  }

  // words: 32-bit program words. entries: {thread: start address}. Stops everything, then starts the threads in entries.
  load(words, entries, laneOwner = 0, memory = []) {
    this.clean();
    if (memory.length) this.write(1, 0, memory);
    this.start(words, entries, ALL_PINS, laneOwner);
  }

  start(words, entries, pins, laneOwner) {
    this.runThreads(0);
    for (let a = 0; a < words.length; a += 32) this.write(0, 2 * a, words.slice(a, a + 32).flatMap((w) => [w & 0xFFFF, w >>> 16]));
    this.write(2, 4, [0, 1, 2, 3].map((t) => entries[t] ?? 0));
    this.write(2, 8, pins);
    this.write(2, 12, [laneOwner]);
    this.runThreads(Object.keys(entries).reduce((mask, t) => mask | 1 << t, 0));
  }

  // The lanes that broke the promise of docs/SPEC.md section 6. Unlike the Python driver it leaves the alarm on, for the lamp.
  alarms() { const a = this.read(2, 1)[0] >> 13 & 3; return [0, 1].filter((lane) => a >> lane & 1); }

  queueFull(thread) { return (this.read(2, 2)[0] >> thread & 1) === 1; }
  push(thread, value) { this.write(3, thread, [value]); }

  // Next {thread, value} from the host queue, or null
  pop() {
    const [head, value] = this.read(3, 0, 2);
    return head >> 15 ? { thread: head >> 12 & 3, value } : null;
  }
}
