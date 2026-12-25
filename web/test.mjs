// SPDX-License-Identifier: Apache-2.0
// Checks the playground, with the simulation taken out of index.html.    node web/test.mjs [random programs] [changed programs]
// Needs Icarus Verilog and Python 3 (PYTHON, default python3). web/build.sh runs it at the end.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { crc32 as zlibCrc32 } from 'node:zlib';
import { AsmError, assemble } from './asm.js';
import { CLEAN, startChip, TRACE_BIT, US } from './chip.js';
import { pack } from './pack.mjs';
import { MENU, misplaced, passFrame, run } from './programs.js';
import { bitsOf, crc32, decode, fcsRight, hex, levelAt, MESSAGE, udpFrame, wave } from './signals.js';

const path = (name) => fileURLToPath(new URL(name, import.meta.url));
const text = (name) => readFileSync(path(name), 'utf8').replaceAll('\r\n', '\n');
const python = process.env.PYTHON ?? 'python3', temporary = mkdtempSync(join(tmpdir(), 'playground-'));
const html = text('index.html'), wasm = Buffer.from(/id="chip">([^<]+)</.exec(html)[1], 'base64');
const chip = await startChip(wasm);
let failures = 0;

async function check(name, f) {
  const start = performance.now();
  let line;
  try { line = `ok    ${name}: ${await f()}`; } catch (e) { failures++; line = `FAIL  ${name}: ${e.message}`; }
  console.log(`${line} (${((performance.now() - start) / 1000).toFixed(1)} s)`);
}

// ---------------------------------------------------------------- the file
await check('index.html', () => {
  assert.ok(html === pack(wasm), 'it is not what pack.mjs makes of the files here: run web/build.sh');
  const verilog = ['project', 'ss_core', 'ss_host', 'ss_lane', 'ss_mem'].reduce((h, f) => h.update(text(`../src/${f}.v`)), createHash('sha256')).digest('hex');
  assert.equal(chip.verilog, verilog, 'the simulation was made from other Verilog than src/: run web/build.sh');
  assert.ok(html.length < 1.5e6, `${html.length} bytes are too many`);
  const urls = html.match(/https?:\/\/[^\s"'`<>)]+/g).filter((u) => !u.startsWith('https://github.com/nasserwahbeh/slipstream'));
  assert.deepEqual(urls, [], 'links to other sites');
  assert.doesNotMatch(html, /\bfetch\(|XMLHttpRequest|WebSocket|sendBeacon|\bimport\s*\(|@import|url\(|<(img|iframe|script|link)[^>]+(src|href)="(?!data:)/, 'it asks for something from outside');
  for (const part of [html, wasm.toString('latin1')]) assert.doesNotMatch(part, /\/home\/|[/\\]Users[/\\]/, 'a path of the computer that built it');
  return `${html.length} bytes, made from the files here and from the Verilog in src/, asks no other site`;
});

// ---------------------------------------------------------------- the assembler
const cases = JSON.parse(execFileSync(python, [path('cases.py'), ...(process.argv.length > 2 ? process.argv.slice(2) : ['3000', '10000'])],
  { maxBuffer: 2 ** 30, encoding: 'utf8', env: { ...process.env, PYTHONIOENCODING: 'utf8', PYTHONWARNINGS: 'ignore', PYTHONDONTWRITEBYTECODE: '1' } }));

await check('assembler', () => {
  const files = Object.fromEntries(cases.files.map((c) => [c.name, c.text])), count = { accepted: 0, refused: 0 };
  const plain = (message) => message.replace('cannot evaluate', 'cannot parse');      // Python can read more expressions than it accepts
  for (const c of [...cases.files, ...cases.random, ...cases.refused, ...cases.changed]) {
    const source = c.text ?? files[c.name].slice(0, c.start) + c.new + files[c.name].slice(c.end);
    const what = `${c.name ?? 'random program'} ${c.new === undefined ? '' : `with ${JSON.stringify(c.new)} at ${c.start}`}`;
    let program, error;
    try { program = assemble(source, c.defs); } catch (e) { if (!(e instanceof AsmError)) throw e; error = e; }
    if (c.words) {
      assert.ok(!error, `${what}: refused here only, ${error?.message}`);
      assert.deepEqual([program.words, program.entry], [c.words, c.entry], `${what}: other words`);
      count.accepted++;
      continue;
    }
    assert.ok(error, `${what}: accepted here only, Python says ${c.error ?? c.crash}`);
    assert.ok(c.error, `${what}: the Python assembler crashes, ${c.crash}`);
    assert.equal(plain(error.message), plain(c.error), what);
    count.refused++;
  }
  assert.deepEqual(assemble(text('../sw/board/clean.s')).words, CLEAN, 'the clean-up program in chip.js is old');
  return `${cases.files.length} files, ${cases.random.length} random and ${cases.changed.length} changed programs: ${count.accepted} give the same words as `
    + `sw/ssasm.py, ${count.refused} are refused at the same line for the same reason`;
});

// ---------------------------------------------------------------- the simulation against Icarus Verilog
const numbers = (s) => (s ?? '').split(/\s+/).filter(Boolean).map((v) => parseInt(v, 16));
const programs = Object.fromEntries(MENU.flatMap((g) => g.programs).map((p) => [p.file, p]));
const runMenu = (p, change = {}, source = text(`../${p.file}`)) => run(chip, assemble(source), { queue: [numbers(p.words), [], [], []], memory: numbers(p.memory),
  laneOwner: p.lanes ?? 0, outside: p.outside, bytes: numbers(p.bytes), clocks: p.time * US, ...change });
const PRICE = { V0: 0x30, V1: 0x30, V2: 0x39, V3: 0x39 };                                               // 0099

const bench = join(temporary, 'replay.vvp'), log = join(temporary, 'run.txt');
execFileSync('iverilog', ['-g2012', '-DFUNCTIONAL', '-DSIM', '-s', 'replay', '-o', bench, path('replay.v'), ...['project', 'ss_core', 'ss_lane', 'ss_host', 'ss_mem', 'sram_bb'].map((f) => path(`../src/${f}.v`)),
  ...['512x32_c2_bm_bist', '1024x16_c2_bm_bist', 'core_behavioral_bm_bist'].map((f) => path(`../test/sram_model/RM_IHPSG13_1P_${f}.v`))]);

async function logged(f) {
  chip.logSteps(true);
  await f();
  chip.logSteps(false);
  return chip.steps();
}
function icarus(steps) {
  const lines = [];
  for (let i = 0; i < steps.length; i += 2) lines.push(`${steps[i].toString(16)} ${steps[i + 1].toString(16)}\n`);
  writeFileSync(log, lines.join(''));
  return JSON.parse(execFileSync('vvp', ['-n', bench, `+run=${log}`], { encoding: 'utf8' }).split('\n')[0]);
}
const RUNS = {
  'uart.s': () => runMenu(programs['firmware/uart.s'], { clocks: 30000 }),
  'eth_rewrite.s, part 1': () => passFrame(chip, assemble(text('../firmware/eth_rewrite.s'), PRICE), udpFrame(MESSAGE)),
  'eth_rewrite.s, a frame 0.05 % too slow': () => passFrame(chip, assemble(text('../firmware/eth_rewrite.s'), PRICE), udpFrame(MESSAGE), 2, 6.003),
  'eth_port.s': () => runMenu(programs['firmware/eth_port.s']),
  'i2c_controller.s': () => runMenu(programs['firmware/i2c_controller.s']),
};
for (const [name, f] of Object.entries(RUNS)) {
  await check(`Icarus Verilog, ${name}`, async () => {
    const steps = await logged(f), r = icarus(steps);
    assert.equal(r.moments, steps.length / 2);
    assert.equal(r.different, 0, `${r.different} of ${r.moments} moments differ, the first is number ${r.first}`);
    assert.equal(r.unknown, 0, `Icarus does not know an output at ${r.unknown} moments`);
    return `all 24 output bits are equal at ${r.moments} moments, two or more in every clock from the reset on`;
  });
}
await check('Icarus Verilog, with half a bit of the frame inverted on purpose', async () => {
  const steps = await logged(RUNS['eth_rewrite.s, part 1']), changes = [];
  for (let i = 2; i < steps.length; i += 2) if ((steps[i] ^ steps[i - 2]) & 0x800) changes.push(i);     // ui3
  const at = changes[changes.length >> 1];
  for (let i = at; i < at + 12; i += 2) steps[i] ^= 0x800;                                              // three clocks
  const r = icarus(steps);
  assert.ok(r.different > 0, 'it found no difference: the comparison is worth nothing');
  return `the comparison notices, ${r.different} moments differ`;
});

// ---------------------------------------------------------------- the menu
// What a pin says, read by other means than those of the page.
const samples = (w, from, step, count) => Array.from({ length: count }, (_, i) => levelAt(w, Math.round(from + i * step)));
const number = (bits) => bits.reduce((v, b) => v * 2 + b, 0), low = (bits) => number([...bits].reverse());
const crc = (bits, width, polynomial, start) => bits.reduce((r, b) => (r << 1 ^ (r >> width - 1 & 1 ^ b ? polynomial : 0)) & 2 ** width - 1, start);

function display(pin) {                                              // HD44780: four bits when E falls, high half first
  const e = pin('uo3').times.filter((_, i) => i % 2), half = e.map((t) => [levelAt(pin('uo2'), t - 1), number(['uio7', 'uio6', 'uio5', 'uio4'].map((p) => levelAt(pin(p), t - 1)))]);
  return Array.from({ length: half.length / 2 }, (_, i) => `${half[2 * i][0] ? 'data' : 'command'} ${hex(half[2 * i][1] * 16 + half[2 * i + 1][1])}`).join(', ');
}
function keyboard(pin) {                                             // PS/2: a bit when the clock falls
  const b = pin('uio1').times.filter((_, i) => i % 2 === 0).map((t) => levelAt(pin('uio0'), t));
  return `${b.length} bits, start ${b[0]}, ${hex(low(b.slice(1, 9)))}, ${b.slice(1, 10).filter(Boolean).length % 2 ? 'odd' : 'even'}, stop ${b[10]}`;
}
function bursts(w) {                                                 // where the infrared carrier begins and ends, in microseconds
  const list = [];
  w.times.forEach((t) => { if (list.length && t - list.at(-1)[1] < 40 * US) list.at(-1)[1] = t; else list.push([t, t]); });
  return list.map((b) => b.map((t) => t / US));
}
function nec(pin) {
  const b = bursts(pin('uo2')), gaps = b.slice(1).map((x, i) => x[0] - b[i][1]), bits = gaps.slice(1).map((g) => +(g > 1100));
  const [a, notA, c, notC] = [0, 8, 16, 24].map((i) => low(bits.slice(i, i + 8)));
  return `${bits.length} bits after ${Math.round((b[0][1] - b[0][0]) / 100) / 10} ms, address ${hex(a)}, command ${hex(c)}${(a ^ notA) === 255 && (c ^ notC) === 255 ? '' : ', the inverse is wrong'}`;
}
function rc5(pin) {
  const b = bursts(pin('uo2')), begin = b[0][0] - 889, on = (t) => +b.some((x) => t > x[0] && t < x[1]);
  const bits = Array.from({ length: 14 }, (_, i) => [on(begin + 1778 * i + 444), on(begin + 1778 * i + 1333)]);
  return bits.every(([x, y]) => x !== y) ? `address ${hex(number(bits.slice(3, 8).map((x) => x[1])))}, command ${hex(number(bits.slice(8).map((x) => x[1])))}` : 'not a message';
}
function can(pin) {
  const w = pin('uo2'), bit = 120, all = samples(w, w.times.find((t) => !levelAt(w, t)) + bit / 2, bit, 100), bits = [];      // 500 kbit/s
  for (let i = 0, same = 0; bits.length < 19 + 16 + 15; i++) {
    if (same === 5) { if (all[i] === all[i - 1]) return 'a stuffed bit is missing'; same = 1; continue; }
    same = i && all[i] === all[i - 1] ? same + 1 : 1;
    bits.push(all[i]);
  }
  return `identifier ${hex(number(bits.slice(1, 12)), 3)}, ${number(bits.slice(15, 19))} bytes ${hex(number(bits.slice(19, 35)), 4)}, checksum ${crc(bits.slice(0, 35), 15, 0x4599, 0) === number(bits.slice(35)) ? 'right' : 'wrong'}`;
}
function usb(pin) {                                                  // low speed: a change is a 0, no change is a 1
  const w = pin('uio0'), levels = samples(w, w.times[0] - 20, 40, 34), bits = levels.slice(1).map((v, i) => +(v === levels[i]));
  const token = bits.slice(16, 32), rest = crc(token.slice(0, 11), 5, 0x05, 0x1F) ^ 0x1F;
  return `sync ${hex(low(bits.slice(0, 8)))}, packet ${hex(low(bits.slice(8, 16)))}, device ${low(token.slice(0, 7))}, endpoint ${low(token.slice(7, 11))}, checksum ${rest === number(token.slice(11)) ? 'right' : 'wrong'}`;
}
const edited = (at, bytes) => {                                      // the frame of part 1 with other bytes and the checksum that belongs to them
  const f = udpFrame(MESSAGE).slice(0, -4);
  f.splice(at, bytes.length, ...bytes);
  const c = zlibCrc32(Buffer.from(f));
  return [...f, c & 255, c >> 8 & 255, c >> 16 & 255, c >>> 24];
};
const bytes = (list) => list.map((b) => hex(b)).join(' ');

// The words from the host queue as "thread: words", what the page reads from the pins, and what the functions above read
const I2C = 'START A0 ack 10 ack C3 ack 5E ack STOP START A0 ack 10 ack START A1 ack C3 ack 5E nack STOP';
const pulses = (pin) => { const t = pin('uo2').times; return t.filter((_, i) => i % 2).map((down, i) => down - t[2 * i]).join(' '); };
const GIVES = {
  'web/pulses.s': ['0: 0000 0000', pulses, '60 60 60 60 60 60 60 60'],
  'firmware/uart.s': ['1: 0048 0065 006C 006C 006F', 'uo2 48 65 6C 6C 6F', 'ui3 48 65 6C 6C 6F'],
  'firmware/spi_controller.s': ['0: 009F 00A5 003C', 'uo3 9F A5 3C', 'ui3 9F A5 3C'],
  'firmware/spi_target.s': ['0: 009F 0001', 'ui4 9F 01', 'uo2 A5 5A'],
  'firmware/i2c_controller.s': ['0: 0140 0020 0186 00BC 0140 0020 0142 0186 00BD', `uio0 ${I2C}`],
  'firmware/i2c_target.s': [`uio0 ${I2C}`],
  'firmware/jtag.s': ['0: FFFF A5C3'],
  'firmware/swd.s': ['0: 0001 1477 2BA0 0000'],
  'firmware/onewire.s': ['0: 0000 00CC 00BE 0091 0001'],
  'firmware/ws2812.s': ['uo2 00 FF 00 FF 00 00 00 00 FF 40 40 40'],
  'firmware/can_tx.s': ['0: 0001', can, 'identifier 123, 2 bytes CAFE, checksum right'],
  'firmware/usb_ls.s': ['0: FFFF', usb, 'sync 80, packet 69, device 5, endpoint 1, checksum right'],
  'firmware/uart_lane.s': ['1: 0011 0006 0000 0001 0012 0034 00D7 00ED 8000 0000', 'uo2 11 06 00 01 12 34 D7 ED'],
  'firmware/modbus_rewrite.s': ['0: 0000', 'ui3 11 06 00 01 12 34 D7 ED', 'uo2 11 06 00 01 00 FF 9A DA'],
  'firmware/eth_port.s': ['1: 0040', `uo2 ${bytes(udpFrame('Hello'))}`],
  'firmware/eth_rewrite.s': ['0: 0000', `ui3 ${bytes(udpFrame(MESSAGE))}`, `uo2 ${bytes(edited(50, [0xDE, 0xAD, 0xBE, 0xEF]))}`],
  'firmware/eth_tail.s': ['0: 0000', `ui3 ${bytes(udpFrame(MESSAGE))}`, `uo2 ${bytes(edited(20, [0x5A]))}`],
  'firmware/eth_limit.s': ['0: 0008', `ui3 ${bytes(udpFrame(MESSAGE))}`, `uo2 ${bytes(udpFrame(MESSAGE).map((b, i) => (i === 57 ? b ^ 255 : b)))} (checksum wrong)`],
  'heldout/hd44780.s': [display, 'command 28, command 01, data 48, data 69'],
  'heldout/lin.s': ['1: 00CA 00FE 0001', 'uo2 00 (no stop bit) 55 92', 'ui3 CA FE A3'],
  'heldout/nec.s': [nec, '32 bits after 9 ms, address 5A, command 0C'],
  'heldout/ps2_device.s': [keyboard, '11 bits, start 0, 1C, odd, stop 1'],
  'heldout/rc5.s': [rc5, 'address 05, command 35'],
  'heldout/dht22.s': ['0: 0234 00E7 1D00'],
  'heldout/wiegand26.s': ['0: 005A 3039 0001'],
};
const readPins = (r, decoders) => decode(decoders, (p) => wave(r.trace, p, r.zero), r.clocks).map((d) => `${d.pin} ${d.items.map((i) => i.text + (i.wrong ? ` (${i.wrong})` : '')).join(' ')}`);

await check('menu', async () => {
  assert.deepEqual(Object.keys(programs), Object.keys(GIVES));
  for (const p of Object.values(programs)) {
    const r = await runMenu(p), want = [...GIVES[p.file]], pin = (name) => wave(r.trace, name, r.zero);
    const judge = want.findIndex((w) => typeof w === 'function'), got = [];
    for (const t of [0, 1, 2, 3]) { const w = r.words.filter((x) => x.thread === t); if (w.length) got.push(`${t}: ${w.map((x) => hex(x.value, 4)).join(' ')}`); }
    got.push(...readPins(r, p.decode));
    if (judge >= 0) got.push(want.splice(judge, 1)[0](pin));
    assert.deepEqual(got, want, `${p.file}: ${got.join(' | ')}`);
    const alarm = p.file === 'firmware/eth_limit.s' ? 2 : 0;         // it spoils a frame on purpose
    assert.ok(!r.full && r.waiting.every((n) => n === 0) && (r.status >> 12 & 7) === alarm, `${p.file}: status ${hex(r.status, 4)}, waiting ${r.waiting}`);
    const names = new Set([...assemble(text(`../${p.file}`)).pins.values(), ...p.decode.split(/[\s,]+/)]);
    assert.ok([...names].some((n) => n in TRACE_BIT && pin(n).times.length), `${p.file}: nothing moves`);
  }
  const midi = text('../firmware/uart.s').replace(/\.equ P \d+/, '.equ P 1920').replace(/\.equ F \d+/, '.equ F 0');
  const r = await runMenu(programs['firmware/uart.s'], {}, midi);
  assert.deepEqual([readPins(r, 'uart uo2 31250'), r.words.length], [['uo2 48 65 6C 6C 6F'], 5], 'MIDI');
  return `${Object.keys(programs).length} programs do what the page says`;
});

// ---------------------------------------------------------------- part 1
await check('part 1', () => {
  for (const f of [[], udpFrame(MESSAGE), udpFrame('Hello'), bitsOf([1, 2, 255])]) assert.equal(crc32(f), zlibCrc32(Buffer.from(f)), 'crc32');
  const sent = udpFrame(MESSAGE), header = sent.slice(14, 34).reduce((s, b, i) => s + (i % 2 ? b : b << 8), 0);
  assert.equal((header & 0xFFFF) + (header >> 16), 0xFFFF, 'checksum of the IP header');
  const source = text('../firmware/eth_rewrite.s'), right = assemble(source, PRICE), wrong = assemble(misplaced(source), PRICE);
  assert.equal(right.words.filter((w, i) => w !== wrong.words[i]).length, 1, 'the faulty program must differ in one instruction');
  const good = edited(50, [0x30, 0x30, 0x39, 0x39]), damage = (f) => f.map((b, i) => (i === 65 ? b ^ 1 : b));
  for (let seed = 1; seed <= 10; seed++) {                           // other random contents of the registers and memories every time
    for (const [name, program, frame, valid, lamp, report] of [['good', right, sent, true, false, 0], ['damaged', right, damage(sent), false, false, 0],
      ['faulty', wrong, sent, true, true, 64], ['damaged and faulty', wrong, damage(sent), false, true, 64]]) {
      const r = passFrame(chip, program, frame, seed), what = `${name}, power-up ${seed}`;
      assert.deepEqual(r.came.bytes, frame, `${what}: the frame that came in`);
      assert.deepEqual([fcsRight(r.came.bytes), fcsRight(r.left.bytes)], [valid, valid], `${what}: checksums`);
      assert.deepEqual([r.lamp, r.alarms, r.report], [lamp, lamp ? [0] : [], report], `${what}: alarm`);
      assert.deepEqual(r.delay, [12, 12], `${what}: delay`);
      if (program === right) assert.deepEqual(r.left.bytes, name === 'good' ? good : damage(good), `${what}: the frame that left`);
      else assert.deepEqual(r.left.bytes.flatMap((b, i) => (b === frame[i] ? [] : [i])), [51, 52, 53, 65, 66, 67, 68], `${what}: changed bytes`);
    }
  }
  return 'four cases with ten power-ups each: checksums, bytes, alarm and the delay of 12 clocks are as the page says';
});

rmSync(temporary, { recursive: true });
console.log(failures ? `${failures} checks FAILED` : 'all checks passed');
process.exitCode = failures ? 1 : 0;
