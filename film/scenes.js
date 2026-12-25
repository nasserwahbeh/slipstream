// SPDX-License-Identifier: Apache-2.0
// The pictures of the film, and of the short loop in the README. draw(context, film, t) paints second t.
// film holds what the chip did in make.mjs: bytes, waves, alarms.
const W = 1920, H = 1080, BIT = 6, BYTE = 48;                        // clocks at 60 MHz
const C = { paper: '#121519', panel: '#1a1e23', box: '#262c33', line: '#39424c', ink: '#e8ebee', soft: '#a0aab5', accent: '#6db3f8',
  mark: '#ffc46b', markBack: '#49340f', bad: '#ff9c92', badBack: '#55211c', good: '#6fd598' };
const SANS = '"Segoe UI", system-ui, sans-serif', MONO = '"Cascadia Mono", Consolas, monospace';
const TEXT = 42, PRICE = 50, AMOUNT = 65;                            // where the message, the price and the amount start in the frame
export const FILM = [[0, 6.5, title], [6.5, 20.5, rewrite], [20.5, 28, checksum], [28, 36, delay], [36, 45.5, damaged], [45.5, 60.5, faulty], [60.5, 74, limit], [74, 85.5, protocols], [85.5, 95.5, end]];
export const LOOP = [[0, 8, loopPins], [8, 12.4, loopChecksum]];

let g;
const clamp = (x) => Math.max(0, Math.min(1, x)), ease = (x) => { x = clamp(x); return x * x * (3 - 2 * x); };
const shown = (t, from, to = 1e9, fade = .5) => ease((t - from) / fade) * ease((to - t) / fade);
const char = (b) => (b > 31 && b < 127 ? String.fromCharCode(b) : null), hex = (b) => b.toString(16).toUpperCase().padStart(2, '0');

function text(s, x, y, { size = 34, color = C.ink, weight = 400, align = 'left', font = SANS, alpha = 1 } = {}) {
  g.globalAlpha = clamp(alpha); g.fillStyle = color; g.font = `${weight} ${size}px ${font}`; g.textAlign = align; g.textBaseline = 'alphabetic';
  g.fillText(s, x, y); g.globalAlpha = 1;
}
function box(x, y, w, h, color, { alpha = 1, radius = 6, stroke } = {}) {
  g.globalAlpha = clamp(alpha); g.beginPath(); g.roundRect(x, y, w, h, radius);
  if (color) { g.fillStyle = color; g.fill(); }
  if (stroke) { g.strokeStyle = stroke; g.lineWidth = 2; g.stroke(); }
  g.globalAlpha = 1;
}
const caption = (t, lines) => lines.forEach(([from, to, ...rows]) => rows.forEach((s, i) => text(s, W / 2, 150 + 62 * i, { size: 48, weight: 600, align: 'center', alpha: shown(t, from, to) })));

// One pin from clock a to clock b. x turns a clock into a place.
function wave({ first, times }, x, a, b, high, low, color) {
  let level = first, i = 0;
  while (i < times.length && times[i] <= a) { level ^= 1; i++; }
  g.beginPath(); g.moveTo(x(a), level ? high : low);
  for (; i < times.length && times[i] < b; i++) { g.lineTo(x(times[i]), level ? high : low); level ^= 1; g.lineTo(x(times[i]), level ? high : low); }
  g.lineTo(x(b), level ? high : low);
  g.strokeStyle = color; g.lineWidth = 3; g.lineJoin = 'round'; g.stroke();
}

function title(f, t) {
  text('Slipstream', W / 2, 470, { size: 150, weight: 700, align: 'center', alpha: shown(t, .2, 6.2) });
  text('A chip that changes a message while it passes through,', W / 2, 590, { size: 48, align: 'center', color: C.soft, alpha: shown(t, 1.2, 6.2) });
  text('and corrects its checksum on the way.', W / 2, 656, { size: 48, align: 'center', color: C.soft, alpha: shown(t, 1.2, 6.2) });
}

// ---------------------------------------------------------------- the two pins, about a million times slower
const NOW = 1640, SCALE = 5.7;                                        // where the present is, pixels per clock
function pins(f, now, alpha = 1) {
  const x = (c) => NOW + (c - now) * SCALE, left = now - (NOW - 330) / SCALE;
  const row = (name, note, frame, w, y, color, isMark) => {
    text(name, 120, y + 40, { size: 40, weight: 600, color, alpha }); text(note, 120, y + 80, { size: 28, color: C.soft, alpha });
    g.save(); g.beginPath(); g.rect(330, y - 20, NOW - 330, 260); g.clip(); g.globalAlpha = alpha;
    wave(w, x, left, now, y, y + 90, color);
    frame.times.forEach((at, i) => {
      if (at > now || at + BYTE < left) return;
      const wide = Math.min(BYTE, now - at) * SCALE, ready = now >= at + BYTE, mark = isMark(i);
      box(x(at) + 3, y + 122, Math.max(0, wide - 6), 82, mark ? C.markBack : C.box, { alpha });
      if (ready) text(char(frame.bytes[i]) ?? hex(frame.bytes[i]), x(at + BYTE / 2), y + 181, { size: 52, weight: 600, align: 'center', font: MONO, color: mark ? C.mark : C.ink, alpha });
    });
    g.restore();
  };
  row('in', 'from the sender', f.came, f.waves.in, 330, C.accent, () => false);
  row('out', 'to the receiver', f.left, f.waves.out, 660, C.mark, (i) => i >= PRICE && i < PRICE + 4);
  const a = f.came.times[PRICE], b = f.left.times[PRICE], on = alpha * ease((NOW - 130 - x(b)) / 40) * ease((x(a) - 340) / 60);      // the same moment on both pins
  g.globalAlpha = clamp(on); g.fillStyle = C.ink; g.fillRect(x(a) - 1, 536, 3, 92); g.fillRect(x(b) - 1, 590, 3, 38); g.fillRect(x(a), 608, x(b) - x(a), 3); g.globalAlpha = 1;
  if (on > 0) text(`${((b - a) / 60).toFixed(1)} \u00b5s`, x(b) + 14, 621, { size: 30, weight: 600, alpha: on });
  g.globalAlpha = alpha * .8; g.fillStyle = C.soft; g.fillRect(NOW, 300, 2, 590); g.globalAlpha = 1;
  text('now', NOW + 14, 322, { size: 28, color: C.soft, alpha });
}
function rewrite({ good }, t) {
  caption(t, [[0, 5.4, 'An Ethernet frame passes through the chip.'], [5.6, 13.6, 'A small program in the chip changes the price', 'while the frame is on its way.']]);
  const from = good.came.times[TEXT + 1], to = good.came.times[PRICE + 7];
  pins(good, from + (to - from) * clamp((t - .3) / 12.8), shown(t, .2, 13.8));
  text('10 Mbit/s, shown about a million times slower', W / 2, 970, { size: 32, color: C.soft, align: 'center', alpha: shown(t, .6, 13.6) });
}

function loopPins({ good }, t) {
  const from = good.came.times[PRICE - 1], to = good.came.times[PRICE + 6];
  text('The chip changes the price while the frame passes through,', W / 2, 190, { size: 50, weight: 600, align: 'center' });
  pins(good, from + (to - from) * clamp(t / 7.6));
  text('10 Mbit/s Ethernet, shown about a million times slower', W / 2, 970, { size: 34, color: C.soft, align: 'center' });
}

// ---------------------------------------------------------------- a frame as two rows of cells
const CELL = 39, LEFT = 150;
function rows(before, after, sent, alpha, inUntil = 1e9, outUntil = 1e9, showIn = 1, showOut = 1) {
  const n = before.length, x = (i) => (i < n - 4 ? LEFT + (i - TEXT) * CELL : LEFT + (n - 4 - TEXT) * CELL + 40 + (i - n + 4) * 62);
  const line = (bytes, y, name, until, on, kind) => {
    text(name, 120, y + 48, { size: 40, weight: 600, color: name === 'in' ? C.accent : C.mark, alpha: alpha * on, align: 'right' });
    for (let i = TEXT; i < n && i < until; i++) {
      const check = i >= n - 4, k = kind(i), c = check || k === 'wrong' ? hex(bytes[i]) : char(bytes[i]) ?? hex(bytes[i]);
      box(x(i), y, (check ? 62 : CELL) - 3, 70, k === 'wrong' || k === 'hurt' ? C.badBack : k ? C.markBack : C.box, { alpha: alpha * on, radius: 4 });
      text(c, x(i) + (check ? 59 : CELL - 3) / 2, y + 48, { size: c.length > 1 && !check ? 25 : 36, weight: k ? 700 : 400, align: 'center', font: MONO,
        color: k === 'wrong' || k === 'hurt' ? C.bad : k ? C.mark : C.ink, alpha: alpha * on });
    }
  };
  line(before, 360, 'in', inUntil, showIn, (i) => (before[i] !== sent[i] ? 'hurt' : ''));
  line(after, 600, 'out', outUntil, showOut, (i) => (after[i] === before[i] ? (before[i] !== sent[i] ? 'hurt' : '') : (i >= PRICE && i < PRICE + 4) || i >= n - 4 ? 'new' : 'wrong'));
  return { check: x(n - 4) + 122, price: x(PRICE) + 2 * CELL, amount: x(AMOUNT) + 2 * CELL };
}
const verdict = (right, x, y, alpha) => text(right ? 'checksum valid' : 'checksum wrong', x, y, { size: 34, weight: 600, align: 'center', color: right ? C.good : C.bad, alpha });
const note = (s, x, y, color, alpha) => text(s, x, y, { size: 34, weight: 600, align: 'center', color, alpha });

function checksum({ good }, t) {
  caption(t, [[0, 7.2, 'The old checksum no longer fits.', 'So the chip corrects that too, in the last four bytes.']]);
  const a = shown(t, .1, 7.3), at = rows(good.came.bytes, good.left.bytes, good.came.bytes, a);
  verdict(good.inRight, at.check, 480, a * shown(t, .8)); verdict(good.outRight, at.check, 720, a * shown(t, 1.8));
  note('new price', at.price, 720, C.mark, a * shown(t, .8));
}
function loopChecksum({ good }) {
  text('and corrects the checksum in the last four bytes.', W / 2, 190, { size: 50, weight: 600, align: 'center' });
  const at = rows(good.came.bytes, good.left.bytes, good.came.bytes, 1);
  verdict(good.inRight, at.check, 480, 1); verdict(good.outRight, at.check, 720, 1); note('new price', at.price, 720, C.mark, 1);
}
function delay({ good }, t) {
  caption(t, [[0, 7.7, 'The chip never waits for the whole frame.']]);
  const a = shown(t, .2, 7.7), full = 1500, x = 210, us = good.delay[1] / 60;
  text(`Delay through the chip: ${us.toFixed(1)} \u00b5s, two bits`, x, 400, { size: 40, weight: 600, color: C.mark, alpha: a });
  box(x, 425, full * us / 57.6, 80, C.mark, { alpha: a, radius: 2 });
  text('Collect even the shortest frame, then send it on: 57.6 \u00b5s', x, 640, { size: 40, weight: 600, color: C.soft, alpha: a * shown(t, .8) });
  box(x, 665, full * ease((t - 1.2) / 3.5), 80, C.line, { alpha: a, radius: 2 });
  text('Bars to scale', x, 830, { size: 28, color: C.soft, alpha: a * shown(t, 1) });
}
function damaged({ hurt, good }, t) {
  caption(t, [[0, 4, 'What if the frame was already damaged?'], [4.2, 9.2, 'It stays damaged. The chip does not hide it,', 'so the receiver throws the frame away.']]);
  const a = shown(t, .1, 9.3), at = rows(hurt.came.bytes, hurt.left.bytes, good.came.bytes, a, 1e9, 1e9, 1, shown(t, 3.6));
  note('one bit was hit', at.amount, 480, C.bad, a * shown(t, .8)); verdict(hurt.inRight, at.check, 480, a * shown(t, 1.6));
  verdict(hurt.outRight, at.check, 720, a * shown(t, 4.6));
}
function faulty({ wrong }, t) {
  caption(t, [[0, 4, 'And if the program in the chip is wrong?', 'Here one instruction is different.'], [4.2, 8.8, 'Four bytes come out wrong, yet the checksum is valid.', 'No receiver can tell from it.'],
    [9, 14.7, 'The chip can. It raises an alarm that no program can clear:', 'proved for every program you could load.']]);
  const a = shown(t, .1, 14.8), at = rows(wrong.came.bytes, wrong.left.bytes, wrong.came.bytes, a, 1e9, 1e9, 1, shown(t, 3.4));
  verdict(wrong.inRight, at.check, 480, a * shown(t, .8)); note('wrong bytes', at.amount, 720, C.bad, a * shown(t, 4.4)); verdict(wrong.outRight, at.check, 720, a * shown(t, 5.2));
  const on = wrong.lamp && t > 9.2, glow = on ? shown(t, 9.2) : 0;
  g.globalAlpha = a; g.beginPath(); g.arc(860, 865, 30, 0, 7); g.fillStyle = C.box; g.fill(); g.strokeStyle = C.line; g.lineWidth = 3; g.stroke();
  g.globalAlpha = a * glow; g.beginPath(); g.arc(860, 865, 46, 0, 7); g.fillStyle = C.badBack; g.fill(); g.beginPath(); g.arc(860, 865, 30, 0, 7); g.fillStyle = '#ff5a4d'; g.fill(); g.globalAlpha = 1;
  text(on ? 'ALARM' : 'alarm pin', 920, 881, { size: 46, weight: on ? 700 : 400, color: on ? '#ff5a4d' : C.soft, alpha: a });
}

function limit({ stopped }, t) {
  caption(t, [[0, 3.6, 'Another program: no order above 99 may arrive.'], [3.8, 7.8, 'This one asks for 100. By the time the chip knows that,', 'the beginning of the frame has already left.'],
    [8, 13.2, 'So it inverts one byte behind the price. The receiver', 'finds the checksum wrong and drops the order.']]);
  const n = stopped.came.bytes.length, a = shown(t, .1, 13.3), read = TEXT + (PRICE + 4 - TEXT) * clamp((t - .6) / 2.8), i = t < 8 ? read : read + (n - PRICE - 4) * clamp((t - 8) / 1.6);
  const at = rows(stopped.came.bytes, stopped.left.bytes, stopped.came.bytes, a, i, i - 1 + clamp((t - 9.4) / .2));                  // a quarter of a byte behind, shown as one
  note('above the limit', at.price, 480, C.bad, a * shown(t, 3.8)); note('one byte inverted', at.price + 5 * CELL, 720, C.bad, a * shown(t, 9.8));
  verdict(stopped.inRight, at.check, 480, a * shown(t, 9.8)); verdict(stopped.outRight, at.check, 720, a * shown(t, 9.8));
  text('Orders up to 99 pass untouched.', W / 2, 900, { size: 36, color: C.soft, align: 'center', alpha: a * shown(t, 10.6) });
}

const GROUPS = [
  ['11 that it was designed with', ['UART', 'SPI', 'I2C', 'Ethernet', 'USB low speed', 'CAN sending', 'JTAG', 'SWD', '1-Wire', 'WS2812', 'Modbus'], C.accent],
  ['8 drawn by a hash from a list of 20, after the hardware was frozen', ['DHT22', 'HD44780', 'LIN', 'MIDI', 'NEC infrared', 'PS/2', 'RC5 infrared', 'Wiegand'], C.soft],
  ['12 drawn by a public random number from sigrok\u2019s list, and read back by sigrok', ['AC\u201997', 'FlexRay', 'SIRC infrared', 'NFC Miller', 'fan PWM', 'PT2262 radio', 'SAE J1850', 'SD card commands', 'stepper motor', 'T55xx RFID', 'TLC5620', 'XY2-100 laser'], C.mark],
];
function protocols(f, t) {
  const a = shown(t, .1, 11.3);
  text('One chip, 31 protocols. Only the program changes.', W / 2, 130, { size: 48, weight: 600, align: 'center', alpha: a });
  let y = 230, k = 0;
  for (const [name, list, color] of GROUPS) {
    text(name, 150, y, { size: 34, weight: 600, color, alpha: a * shown(t, .4 + k * .16) });
    let x = 150; y += 26;
    for (const p of list) {
      g.font = `400 32px ${SANS}`; const w = g.measureText(p).width + 34, on = a * shown(t, .6 + k++ * .16, 1e9, .3);
      if (x + w > 1800) { x = 150; y += 74; }
      box(x, y, w, 60, C.panel, { alpha: on, stroke: color }); text(p, x + 17, y + 41, { size: 32, alpha: on }); x += w + 12;
    }
    y += 140;
  }
}
function end(f, t) {
  const a = shown(t, .1), [x, y, w, tall] = [24, 9, 954, 393], h = 1160 * tall / w;          // the picture without its white margin
  g.globalAlpha = a; g.drawImage(f.layout, x, y, w, tall, 380, 80, 1160, h); g.globalAlpha = 1;
  text('Laid out for a 130 nm process. The layout passes Tiny Tapeout\u2019s official precheck.', W / 2, 80 + h + 60, { size: 34, color: C.soft, align: 'center', alpha: a * shown(t, .6) });
  [['53,032', 'random edits, none wrong'], ['400', 'random programs agree with a second model'], ['60', 'tests on the final gates']].forEach(([n, s], i) => {
    const on = a * shown(t, 1.4 + i * .5); text(n, 400 + i * 560, 750, { size: 72, weight: 700, align: 'center', color: C.mark, alpha: on }); text(s, 400 + i * 560, 800, { size: 30, align: 'center', color: C.soft, alpha: on }); });
  text('Run it yourself, in the browser: github.com/nasserwahbeh/slipstream', W / 2, 920, { size: 44, weight: 600, align: 'center', color: C.accent, alpha: a * shown(t, 3.4) });
}

export function draw(context, film, t, scenes = FILM) {
  g = context; g.globalAlpha = 1; g.fillStyle = C.paper; g.fillRect(0, 0, W, H);
  for (const [from, to, scene] of scenes) if (t >= from && t < to) scene(film, t - from);
  text('Simulation of the chip\u2019s own Verilog. It has not run on silicon or on an FPGA board yet.', W / 2, 1048, { size: 26, color: C.soft, align: 'center' });
}
