// SPDX-License-Identifier: Apache-2.0
// The page: part 1 sends one frame through the chip, part 2 runs any program.
import { assemble, AsmError } from './asm.js';
import { startChip, TRACE_BIT, US } from './chip.js';
import { OUTSIDE } from './outside.js';
import { MENU, misplaced, passFrame, run } from './programs.js';
import { Scope } from './scope.js';
import { ascii, decode, DECODERS, fcsRight, hex, MESSAGE, udpFrame, wave } from './signals.js';

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...children) => { const e = Object.assign(document.createElement(tag), props); e.append(...children); return e; };
const HEADERS = 42, PRICE = 50, REPOSITORY = 'https://github.com/nasserwahbeh/slipstream/blob/main/';
const sources = JSON.parse($('programs').textContent);               // {file: text}, put here by pack.mjs
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

// ---------------------------------------------------------------- part 1
const flight = { scope: new Scope($('frame-waves'), 'The frame before and after the chip'), seed: 1 };

function send() {
  const price = [...$('price').value.padEnd(4).slice(0, 4)].map((c) => c.charCodeAt(0) & 255);
  const source = sources['firmware/eth_rewrite.s'], faulty = $('faulty').checked;
  const program = assemble(faulty ? misplaced(source) : source, Object.fromEntries(price.map((v, i) => [`V${i}`, v])));
  const sent = udpFrame(MESSAGE), received = [...sent];
  if ($('damage').checked) received[HEADERS + MESSAGE.indexOf('0250')] ^= 1;               // one bit: 0250 becomes 1250
  const r = passFrame(flight.chip, program, received, flight.seed++), n = sent.length;
  const [before, after] = [r.came.bytes, r.left.bytes], [inRight, outRight] = [fcsRight(before), fcsRight(after)];
  const isPrice = (i) => i >= PRICE && i < PRICE + 4;
  const kind = after.map((b, i) => (b === before[i] ? '' : isPrice(i) || i >= n - 4 ? 'named' : 'stray'));
  const damaged = before.map((b, i) => b !== sent[i]), alarm = r.alarms.includes(0);
  const text = (bytes, a, b) => bytes.slice(a, b).map(ascii).join('');

  $('verdict').textContent = [
    damaged.includes(true) && `The frame was damaged before it reached the chip: the amount says ${text(before, 65, 69)} instead of 0250.`,
    !kind.includes('stray') && (kind.includes('named') ? `The frame leaves saying "${text(after, HEADERS, PRICE + 4)}".` : 'The new price is the old one, so nothing changed.'),
    kind.includes('stray') && 'The faulty program corrected the checksum in the wrong place, and four bytes that nobody named are wrong now.',
    inRight && outRight && !alarm && 'Its checksum is right, so the receiver accepts it.',
    inRight && outRight && alarm && 'The checksum is still right, so the receiver would accept them. The chip notices: its alarm is on.',
    !inRight && !outRight && !alarm && 'The chip does not hide damage: the checksum is still wrong at the output, so the receiver throws the frame away.',
    !outRight && alarm && 'The checksum is wrong, so the receiver throws the frame away. The alarm is on.',
  ].filter(Boolean).join(' ');

  const fact = (name, value, note, tone = '') => el('div', {}, el('dt', { textContent: name }), el('dd', { className: tone }, value, el('small', { textContent: note })));
  const check = (ok) => [ok ? 'right' : 'wrong', 'CRC-32, computed by this page', ok ? 'good' : 'bad'];
  const [least, most] = r.delay, lamp = el('span', { className: r.lamp ? 'lamp on' : 'lamp' });
  $('facts').replaceChildren(
    fact('Checksum coming in', ...check(inRight)), fact('Checksum going out', ...check(outRight)),
    fact('Delay in the chip', `${Math.round(most / US * 1000)} ns`, least === most ? `${most} clocks, the time of two bits` : `${least} to ${most} clocks`),
    fact('Alarm', el('span', {}, lamp, alarm ? 'on' : 'off'), alarm ? 'pin uo1, status bit 13 over SPI' : 'pin uo1 and status bit 13 are 0', alarm ? 'bad' : ''));

  const show = (b, letters) => (letters && ascii(b) !== '.' ? ascii(b) : hex(b));
  const field = ([name, a, b]) => {
    const letters = name === 'message', say = (bytes) => bytes.slice(a, b).map((x) => show(x, letters)).join(letters ? '' : ' ');
    const cells = before.slice(a, b).map((x, i) => el('span', { className: `${kind[a + i]}${damaged[a + i] ? ' damaged' : ''}` },
      el('i', { textContent: show(x, letters) }), el('b', { textContent: show(after[a + i], letters && kind[a + i] !== 'stray') })));
    const rows = el('div', { className: 'rows' }, el('div', {}, el('i', { textContent: 'in' }), el('b', { textContent: 'out' })), el('div', { className: 'cells' }, ...cells));
    rows.setAttribute('role', 'img');
    rows.setAttribute('aria-label', `in: ${say(before)}. out: ${say(after)}`);
    const jump = el('button', { type: 'button', textContent: name, title: 'Show on the wires', onclick: () => look(letters ? PRICE : a) });
    return el('div', { className: 'field' }, jump, rows);
  };
  $('bytes').replaceChildren(...[['message', HEADERS, n - 4], ['checksum', n - 4, n]].map(field));
  $('headers').replaceChildren(...[['addresses', 0, 14], ['IP header', 14, 34], ['UDP header', 34, HEADERS]].map(field));
  $('headers-title').textContent = `The ${HEADERS} bytes before the message: ${kind.slice(0, HEADERS).some(Boolean) ? 'changed' : 'the chip did not change them'}`;

  const items = (frame, tone) => frame.bytes.map((v, i) => ({ from: frame.times[i], to: frame.times[i] + 48, tone: tone(i),
    text: show(v, i >= HEADERS && i < n - 4 && !(frame === r.left && kind[i] === 'stray')) }));
  const look = (i) => {                                              // byte i and the next ones, with the delay marked
    const wide = $('frame-waves').clientWidth > 700 ? 4 : 2;
    flight.scope.data.gap = { from: r.came.times[i], to: r.left.times[i], text: `${Math.round(most / US * 1000)} ns` };
    flight.scope.look(r.came.times[i] - 24, r.left.times[Math.min(i + wide, n) - 1] + 72);
  };
  flight.scope.show({
    rows: [{ name: 'in', pin: 'ui3', wave: r.waves.in, items: items(r.came, (i) => (damaged[i] ? 'bad' : '')) },
      { name: 'out', pin: 'uo2', wave: r.waves.out, items: items(r.left, (i) => ({ named: 'mark', stray: 'bad' }[kind[i]])) }],
    end: r.left.end + 200,
  }, [0, 1000]);
  look(Math.max(kind.indexOf('stray'), PRICE));
}

// ---------------------------------------------------------------- part 2
const bench = { scope: new Scope($('waves'), 'The pins of the chip'), ticket: 0, preset: null };
const preset = (file) => MENU.flatMap((g) => g.programs).find((p) => p.file === file);

function numbers(input, bits) {                                      // the hexadecimal numbers in a field
  return input.value.split(/[\s,]+/).filter(Boolean).map((s) => {
    const v = /^(0x)?[0-9a-f]+$/i.test(s) ? parseInt(s, 16) : NaN;
    if (!(v < 2 ** bits)) throw new Error(`"${s}" is not a hexadecimal number of ${bits} bits or less`);
    return v;
  });
}

function choose(p, text = sources[p.file]) {
  bench.preset = p;
  bench.scope.moved = false;
  $('program').value = p.file;
  $('source').value = text;
  $('about').textContent = p.about;
  $('file').href = REPOSITORY + p.file;
  $('file').textContent = `${p.file} on GitHub`;
  queues().forEach((input, t) => { input.value = t === 0 ? p.words : ''; });
  $('outside').value = p.outside;
  $('sends').value = p.bytes ?? '';
  $('time').value = p.time;
  $('decode').value = p.decode;
  $('memory').value = p.memory ?? '';
  $('lane0').value = (p.lanes ?? 0) & 3;
  $('lane1').value = (p.lanes ?? 0) >> 2;
  outsideChanged();
  textChanged();
  launch();
}

const outsideChanged = () => { $('bytes-label').hidden = !OUTSIDE[$('outside').value].bytes; };

function textChanged() {                                             // a queue for each thread of the program, no more
  const threads = [...$('source').value.matchAll(/^[^;\n]*\.thread\s+([0-3])/gm)].map((m) => +m[1]);
  queues().forEach((input, t) => { input.hidden = input.labels[0].hidden = !(threads.length ? threads : [0]).includes(t); });
  numberLines();
}
const queues = () => [...$('queues').querySelectorAll('input')];

function numberLines(bad) {
  const lines = $('source').value.split('\n').length;
  $('gutter').replaceChildren(...Array.from({ length: lines }, (_, i) => el('div', { textContent: i + 1, className: i + 1 === bad ? 'bad' : '' })), el('div', { textContent: ' ' }));
  $('gutter').scrollTop = $('source').scrollTop;
}

function complain(text, line) {
  $('error').textContent = text;
  numberLines(line);
  if (!line) return;
  const top = (line - 1) * 19;                                       // the line height of the editor
  if (top < $('source').scrollTop || top > $('source').scrollTop + $('source').clientHeight - 40) $('source').scrollTop = top - 100;
}

async function launch() {
  const ticket = ++bench.ticket;
  let program, setup;
  try {
    program = assemble($('source').value);
    const time = Number($('time').value);
    if (!(time > 0 && time <= 200000)) throw new Error('The time must be more than 0 and at most 200000 microseconds');
    setup = { queue: queues().map((q) => (q.hidden ? [] : numbers(q, 16))), memory: numbers($('memory'), 16).slice(0, 1024), outside: $('outside').value,
      laneOwner: $('lane0').value | $('lane1').value << 2, bytes: numbers($('sends'), 8), clocks: Math.ceil(time * US) };
    decode($('decode').value, () => ({ first: 1, times: [] }), 0);   // complains about a decoder that does not exist
  } catch (e) {
    busy(false);
    $('results').classList.add('old');
    complain(e instanceof AsmError && !e.line ? `The program: ${e.message}` : e.message, e.line);
    return;
  }
  complain('');
  busy(true);
  const started = performance.now();
  let rested = started;
  const result = await run(bench.chip, program, setup, async (part) => {
    if (performance.now() - rested > 40) {                           // let the page breathe
      $('progress').hidden = rested === started && part > .5;
      $('progress').value = part;
      await new Promise((r) => { setTimeout(r); });
      rested = performance.now();
    }
    return ticket === bench.ticket;
  });
  if (!result) return;
  busy(false);
  report(program, result, performance.now() - started);
}

function busy(on) {
  $('run').textContent = on ? 'Stop' : 'Run';
  bench.running = on;
  $('results').classList.toggle('old', on);
  if (!on) $('progress').hidden = true;
}

function report(program, r, took) {
  const waves = new Map(), waveOf = (pin) => waves.get(pin) ?? waves.set(pin, wave(r.trace, pin, r.zero)).get(pin);
  const read = decode($('decode').value, waveOf, r.clocks), names = new Map();
  for (const [name, pad] of program.pins) names.set(pad, names.has(pad) ? `${names.get(pad)}/${name}` : name);
  const inTime = (w) => w.times.length && w.times[0] < r.clocks;
  const pins = [...names.keys(), ...Object.keys(TRACE_BIT).filter((p) => !names.has(p) && (inTime(waveOf(p)) || read.some((d) => d.pin === p)))];
  const rows = pins.map((pin) => ({ name: names.get(pin) ?? pin, pin, wave: waveOf(pin), items: read.find((d) => d.pin === pin)?.items }));
  const edges = rows.flatMap((w) => [w.wave.times[0], w.wave.times.at(-1)]).filter((t) => t < r.clocks);
  const from = Math.min(...edges, r.clocks), to = Math.max(...edges, 0), room = Math.max((to - from) * .03, 60);
  const { scope } = bench, view = scope.moved ? [scope.from, scope.to] : bench.preset.view?.map((t) => t * US) ?? (edges.length ? [from - room, to + room] : [0, r.clocks]);
  if (rows.length) scope.show({ rows, end: r.clocks }, view);
  $('waves').hidden = !rows.length;

  const threads = Object.keys(program.entry), stopped = threads.filter((t) => r.status >> t & 1);
  const seconds = took / 1000, time = r.clocks / US;
  if (seconds > .2) $('speed').textContent = `The last long run made ${(r.clocks / took / 1000).toFixed(1)} million clocks per second on this computer. The chip is designed for 60 million.`;
  $('state').textContent = [
    `${plural(program.words.length, 'word')} of program, ${plural(threads.length, 'thread')}. ${time >= 1000 ? `${+(time / 1000).toPrecision(3)} ms` : `${+time.toPrecision(3)} \u00B5s`} of chip time took ${seconds.toFixed(seconds < 1 ? 2 : 1)} s here.`,
    !rows.length && 'No pin changed.',
    ...stopped.map((t) => `Thread ${t} has stopped.`),
    ...r.waiting.map((n, t) => n > 0 && `${plural(n, 'word')} for thread ${t} did not fit into its queue: the program did not take ${n === 1 ? 'it' : 'them'} in time.`),
    ...[0, 1].map((lane) => r.status >> 13 + lane & 1 && `Alarm: lane ${lane} cannot vouch for a frame that it has sent.`),
    r.full && 'The recording is full: the last part of the run is missing.',
  ].filter(Boolean).join(' ');

  const entries = [];
  for (const d of read) entries.push([`${d.pin}, ${d.title}`, d.items.map((i) => i.text + (i.wrong ? ` (${i.wrong})` : '')), d.items.map((i) => i.value)]);
  for (const t of [0, 1, 2, 3]) {
    const words = r.words.filter((w) => w.thread === t).map((w) => w.value);
    if (words.length) entries.push([`Words from thread ${t}`, words.map((v) => hex(v, 4)), words]);
  }
  if (!r.words.length) entries.push(['Words from the chip', ['none'], []]);
  $('read').replaceChildren(...entries.flatMap(([name, texts, values]) => {
    const dd = el('dd', { textContent: texts.slice(0, 400).join(' ') || 'nothing found' });
    if (texts.length > 400) dd.append(` and ${texts.length - 400} more`);
    if (values.length > 1 && values.every((v) => v > 31 && v < 127)) dd.append(el('q', { textContent: String.fromCharCode(...values.slice(0, 400)) }));
    return [el('dt', { textContent: name }), dd];
  }));
}

// ---------------------------------------------------------------- start
async function main() {
  const bytes = Uint8Array.from(atob($('chip').textContent), (c) => c.charCodeAt(0));
  [flight.chip, bench.chip] = [await startChip(bytes), await startChip(bytes)];
  $('hash').textContent = flight.chip.verilog;

  for (const g of MENU) $('program').append(el('optgroup', { label: g.group }, ...g.programs.map((p) => el('option', { value: p.file, textContent: p.name }))));
  for (const [key, o] of Object.entries(OUTSIDE)) $('outside').append(el('option', { value: key, textContent: o.name }));
  for (const t of [0, 1, 2, 3]) {
    $('queues').append(el('label', { htmlFor: `queue${t}`, textContent: `thread ${t}` }), el('input', { id: `queue${t}`, className: 'hex', autocomplete: 'off', spellcheck: false }));
    for (const lane of ['lane0', 'lane1']) $(lane).append(el('option', { value: t, textContent: `thread ${t}` }));
  }
  $('decoders').append(...DECODERS.map((value) => el('option', { value })));

  $('sender').addEventListener('submit', (e) => { e.preventDefault(); send(); });
  for (const id of ['price', 'damage', 'faulty']) $(id).addEventListener('input', send);
  $('open').addEventListener('click', () => {
    let text = sources['firmware/eth_rewrite.s'];
    [...$('price').value.padEnd(4).slice(0, 4)].forEach((c, i) => { text = text.replace(new RegExp(`(\\.equ V${i}) .*`), `$1 0x${hex(c.charCodeAt(0) & 255)}`); });
    choose(preset('firmware/eth_rewrite.s'), $('faulty').checked ? misplaced(text) : text);
    $('write').scrollIntoView();
  });
  $('program').addEventListener('change', () => choose(preset($('program').value)));
  $('outside').addEventListener('change', outsideChanged);
  $('run').addEventListener('click', () => { if (bench.running) { bench.ticket++; busy(false); $('state').textContent = 'Stopped.'; } else launch(); });
  $('undo').addEventListener('click', () => choose(bench.preset));
  $('setup').addEventListener('submit', (e) => { e.preventDefault(); launch(); });
  $('source').addEventListener('input', textChanged);
  $('source').addEventListener('scroll', () => { $('gutter').scrollTop = $('source').scrollTop; });
  $('write').addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); launch(); } });

  send();
  choose(preset('firmware/uart.s'));
}

main().catch((e) => {
  $('broken').hidden = false;
  $('broken').textContent = `The simulation did not start: ${e.message}. It needs a browser with WebAssembly.`;
  $('verdict').textContent = '';
  throw e;
});
