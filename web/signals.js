// SPDX-License-Identifier: Apache-2.0
// Signals on wires: writing them, reading them, and the checksums. Nothing here knows the chip.
// A wave is {first, times}: the level at the start and the clocks at which it changes. A signal is a list of [clock, level].
import { CLOCK, TRACE_BIT, US } from './chip.js';

export const hex = (v, digits = 2) => v.toString(16).toUpperCase().padStart(digits, '0');
export const ascii = (b) => (b > 31 && b < 127 ? String.fromCharCode(b) : '.');

// ---- waves
// The wave of one pin in a recording of the chip, from clock zero on. That clock becomes 0.
export function wave(trace, pin, zero = 0) {
  const bit = TRACE_BIT[pin], times = [];
  let i = 0, first = trace[1] >> bit & 1;                            // if the recording began later than zero
  for (; i < trace.length && trace[i] <= zero; i += 2) first = trace[i + 1] >> bit & 1;
  for (let last = first; i < trace.length; i += 2) {
    const level = trace[i + 1] >> bit & 1;
    if (level !== last) { times.push(trace[i] - zero); last = level; }
  }
  return { first, times };
}

// How many changes happened up to and including clock t
export function changesUntil(w, t) {
  let a = 0, b = w.times.length;
  while (a < b) { const m = a + b >> 1; if (w.times[m] <= t) a = m + 1; else b = m; }
  return a;
}
export const levelAt = (w, t) => w.first ^ changesUntil(w, t) & 1;

// Steps [level, clocks] one after another from clock t on
export function draw(t, steps) {
  return steps.map(([level, length]) => { const at = t; t += length; return [at, level]; });
}

// ---- checksums, bit by bit
export function crc32(bytes) {
  let r = 0xFFFFFFFF;
  for (const b of bytes) {
    r ^= b;
    for (let i = 0; i < 8; i++) r = r & 1 ? r >>> 1 ^ 0xEDB88320 : r >>> 1;
  }
  return ~r >>> 0;
}

// ---- Ethernet, 10 Mbit/s: Manchester code, least significant bit first
const PREAMBLE = [0x55, 0x55, 0x55, 0x55, 0x55, 0x55, 0x55, 0xD5];
export const bitsOf = (bytes) => [...bytes].flatMap((b) => [0, 1, 2, 3, 4, 5, 6, 7].map((i) => b >> i & 1));

// What the frames say. The program in the chip writes over characters 9 to 12.
export const MESSAGE = 'price = 0100, amount = 0250 per order';

// A UDP message from 10.0.0.2 to port 5000 of 10.0.0.1, with its checksum (FCS) at the end
export function udpFrame(text) {
  const data = [...text].map((c) => c.charCodeAt(0) & 255), word = (v) => [v >> 8, v & 255];
  const ip = [0x45, 0, ...word(28 + data.length), 0, 1, 0, 0, 64, 17, 0, 0, 10, 0, 0, 2, 10, 0, 0, 1];
  let sum = 0;
  for (let i = 0; i < 20; i += 2) sum += ip[i] << 8 | ip[i + 1];
  while (sum >> 16) sum = (sum & 0xFFFF) + (sum >> 16);
  [ip[10], ip[11]] = word(~sum & 0xFFFF);
  const frame = [2, 0, 0, 0, 0, 1, 2, 0, 0, 0, 0, 2, 8, 0, ...ip, ...word(1234), ...word(5000), ...word(8 + data.length), 0, 0, ...data];
  while (frame.length < 60) frame.push(0);
  const fcs = crc32(frame);
  return [...frame, fcs & 255, fcs >> 8 & 255, fcs >> 16 & 255, fcs >>> 24];
}
export const fcsRight = (frame) => frame.length >= 64 && crc32(frame.slice(0, -4)) === (frame.at(-4) | frame.at(-3) << 8 | frame.at(-2) << 16 | frame.at(-1) << 24) >>> 0;

// Preamble and frame as a signal that starts at clock t. A 1 is low, then high. The line rests high.
export const ethernetSignal = (frame, t, bit = 6) =>
  [...draw(t, bitsOf([...PREAMBLE, ...frame]).flatMap((b) => [[b ^ 1, bit / 2], [b, bit / 2]])), [t + 8 * bit * (frame.length + 8), 1]];

// Frames on a wire: [{bytes, times: [clock where each byte starts], bits: [clock in the middle of each bit], end}]
export function readEthernet(w, bit = 6) {
  const frames = [], { times } = w;
  for (let i = 0; i < times.length; i++) {
    if (!((w.first ^ i) & 1 ^ 1)) continue;                         // a preamble shows itself with a rising edge in the middle of a 1
    const bits = [], middle = [];
    let at = times[i], k = i, history = 0, inside = false;
    for (;;) {
      const level = w.first ^ (k + 1) & 1;                          // the level after the edge is the bit
      if (inside) { bits.push(level); middle.push(at); }
      history = (history << 1 | level) & 0xFF;
      inside ||= history === 0xAB;
      let next = k + 1;
      while (next < times.length && times[next] < at + bit * 0.75) next++;
      if (next >= times.length || times[next] > at + bit * 1.25) { k = next; break; }
      [k, at] = [next, times[next]];
    }
    if (bits.length >= 8) {
      const bytes = [], start = [];
      for (let b = 0; b + 8 <= bits.length; b += 8) {
        bytes.push(bits.slice(b, b + 8).reduce((v, x, j) => v | x << j, 0));
        start.push(middle[b] - bit / 2);
      }
      frames.push({ bytes, times: start, bits: middle, end: middle.at(-1) + bit / 2 });
      i = k - 1;
    }
  }
  return frames;
}

// ---- serial lines: start bit, 8 data bits from the least significant on, perhaps parity, stop bit
export const serialSteps = (bytes, bit, parity = 'N') => [...bytes].flatMap((b) => {
  const data = bitsOf([b]), odd = data.reduce((a, x) => a ^ x, 0);
  return [0, ...data, ...(parity === 'N' ? [] : [parity === 'E' ? odd : odd ^ 1]), 1].map((level) => [level, bit]);
});

// Every bit is the majority of three looks around its middle
function readSerial(w, bit, parity, end) {
  const items = [], look = (t) => [-.1, 0, .1].reduce((n, d) => n + levelAt(w, t + d * bit), 0) > 1 ? 1 : 0;
  const length = parity === 'N' ? 10 : 11;
  for (let i = 0; i < w.times.length;) {
    const start = w.times[i];
    if ((w.first ^ i) & 1 ^ 1) { i++; continue; }                   // only a falling edge can start a byte
    if (start + (length - .4) * bit > end) break;
    if (look(start + bit / 2)) { i++; continue; }
    let value = 0, ones = 0;
    for (let b = 0; b < 8; b++) { const x = look(start + (b + 1.5) * bit); value |= x << b; ones += x; }
    const parityRight = parity === 'N' || (look(start + 9.5 * bit) + ones) % 2 === (parity === 'E' ? 0 : 1);
    const stop = look(start + (length - .5) * bit), wrong = !stop ? 'no stop bit' : !parityRight ? 'wrong parity' : undefined;
    items.push({ from: start, to: start + (stop ? length : length - .5) * bit, text: hex(value), value, wrong });
    i = changesUntil(w, start + (length - .5) * bit);
  }
  return items;
}

// ---- SPI: 8 bits, the most significant first, while chip select is low
function readSpi(sck, mosi, miso, cs, mode) {
  const out = [[], []], onRising = mode === 0 || mode === 3;
  for (let c = 0; c < cs.times.length; c++) {
    if (!(cs.first ^ c & 1)) continue;                              // chip select falls
    const from = cs.times[c], to = cs.times[c + 1] ?? Infinity;
    let bits = 0, a = 0, b = 0, start = 0;
    for (let i = changesUntil(sck, from); i < sck.times.length && sck.times[i] < to; i++) {
      const t = sck.times[i], rising = !(sck.first ^ i & 1);
      if (rising !== onRising) continue;
      if (!bits) start = t;
      a = a << 1 | levelAt(mosi, t - 1); b = b << 1 | levelAt(miso, t - 1);
      if (++bits < 8) continue;
      const pad = (t - start) / 14;
      out[0].push({ from: start - pad, to: t + pad, text: hex(a), value: a });
      out[1].push({ from: start - pad, to: t + pad, text: hex(b), value: b });
      bits = a = b = 0;
    }
  }
  return out;
}

// ---- I2C: START, bytes with their acknowledge bit, STOP
function readI2c(sda, scl) {
  const items = [];
  const events = [...sda.times.map((t, i) => [t, 0, sda.first ^ i & 1 ^ 1]), ...scl.times.map((t, i) => [t, 1, scl.first ^ i & 1 ^ 1])]
    .sort((x, y) => x[0] - y[0] || y[1] - x[1]);
  let bits = -1, value = 0, from = 0;
  for (const [t, isClock, level] of events) {
    if (!isClock) {
      if (!levelAt(scl, t) || !levelAt(scl, t - 1)) continue;       // data may change while the clock is low
      items.push({ from: t, to: t, text: level ? 'STOP' : 'START', sign: level ? 'P' : 'S' });
      bits = level ? -1 : 0;
      value = 0;
    } else if (bits >= 0) {
      if (level) {
        if (bits === 0) from = t;
        value = value << 1 | levelAt(sda, t);
        bits++;
      } else if (bits === 9) {
        items.push({ from, to: t, text: `${hex(value >> 1)} ${value & 1 ? 'nack' : 'ack'}`, value: value >> 1, ack: !(value & 1) });
        bits = value = 0;
      }
    }
  }
  return items;
}

// ---- WS2812: a long pulse is a 1, a short one a 0. Three bytes for each LED: green, red, blue
function readLeds(w) {
  const items = [];
  let bits = 0, value = 0, start = 0, last = -Infinity;
  for (let i = w.first ? 1 : 0; i + 1 < w.times.length; i += 2) {
    const [up, down] = [w.times[i], w.times[i + 1]];
    if (up - last > 5 * US) bits = value = 0;                       // the standard calls 50 us a reset; no data has pauses like this
    if (!bits) start = up;
    value = value << 1 | (down - up > .6 * US);
    last = down;
    if (++bits === 8) { items.push({ from: start, to: up + 1.25 * US, text: hex(value), value }); bits = value = 0; }
  }
  return items;
}

// ---- "uart uo2 115200 8N1, i2c uio0 uio1" and so on: what the page shows under the waves
export const DECODERS = ['uart uo2 115200 8N1', 'spi uo2 uo3 ui3 uo4 mode 0', 'i2c uio0 uio1', 'ethernet uo2', 'ws2812 uo2'];

// Returns [{pin, title, items: [{from, to, text, value, wrong}]}]. waveOf(pin) gives a wave, end is the last clock of the recording.
export function decode(text, waveOf, end) {
  const pin = (p) => { if (!(p in TRACE_BIT)) throw new Error(`no pin "${p ?? ''}"`); return waveOf(p); };
  return text.split(',').map((s) => s.trim().toLowerCase()).filter(Boolean).flatMap((s) => {
    const [kind, ...a] = s.split(/\s+/);
    if (kind === 'uart') {
      const baud = Number(a[1]), format = /^8([neo])1$/.exec(a[2] ?? '8n1');
      if (!(baud >= 50 && baud <= 1e7)) throw new Error('uart needs a pin and a speed, like uart uo2 115200 8N1');
      if (!format) throw new Error('uart knows 8N1, 8E1 and 8O1');
      return [{ pin: a[0], title: `serial, ${baud} baud`, items: readSerial(pin(a[0]), CLOCK / baud, format[1].toUpperCase(), end) }];
    }
    if (kind === 'spi') {
      const mode = Number(a[5] ?? a[4] ?? 0);
      if (a.length < 4 || !(mode >= 0 && mode < 4)) throw new Error('spi needs clock, out, in and select, like spi uo2 uo3 ui3 uo4 mode 0');
      const [out, back] = readSpi(pin(a[0]), pin(a[1]), pin(a[2]), pin(a[3]), mode);
      return [{ pin: a[1], title: 'SPI', items: out }, { pin: a[2], title: 'SPI', items: back }];
    }
    if (kind === 'i2c') return [{ pin: a[0], title: 'I2C', items: readI2c(pin(a[0]), pin(a[1])) }];
    if (kind === 'ws2812') return [{ pin: a[0], title: 'WS2812', items: readLeds(pin(a[0])) }];
    if (kind === 'ethernet') {
      const items = readEthernet(pin(a[0])).flatMap((f) => f.bytes.map((v, i) => ({ from: f.times[i], to: f.times[i] + 48, text: hex(v), value: v,
        wrong: i === f.bytes.length - 1 && !fcsRight(f.bytes) ? 'checksum wrong' : undefined })));
      return [{ pin: a[0], title: 'Ethernet', items }];
    }
    throw new Error(`no decoder "${kind}": there are uart, spi, i2c, ethernet and ws2812`);
  });
}
