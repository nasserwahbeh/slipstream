// SPDX-License-Identifier: Apache-2.0
// Draws waves on a canvas, like a logic analyser. Drag, buttons, arrow keys and + - move the view; a click sets a mark to measure from.
import { US } from './chip.js';
import { changesUntil } from './signals.js';

const SMALLEST = 24;                                                 // clocks in the narrowest view
const AXIS = 24, HIGH_LOW = 24, ROOM = 16, BOX = 20, EDGE = 1.5;    // CSS pixels

export class Scope {
  constructor(root, label) {
    root.classList.add('scope');
    root.innerHTML = `<div class="tools" role="group" aria-label="${label}: move and zoom"></div><canvas tabindex="0" role="img"></canvas>`;
    this.canvas = root.querySelector('canvas');
    this.label = label;
    this.data = null;
    const tools = root.querySelector('.tools');
    for (const [text, name, act] of [['\u25C0', 'Earlier', () => this.pan(-.4)], ['\u25B6', 'Later', () => this.pan(.4)],
      ['\u2212', 'Zoom out', () => this.zoom(2)], ['+', 'Zoom in', () => this.zoom(.5)], ['All', 'Show everything', () => this.all()]]) {
      const b = document.createElement('button');
      Object.assign(b, { type: 'button', textContent: text, title: name, onclick: act });
      b.setAttribute('aria-label', name);
      tools.append(b);
    }
    this.readout = document.createElement('span');
    this.readout.className = 'readout';
    tools.append(this.readout);
    new ResizeObserver(() => this.draw()).observe(this.canvas);
    matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => this.draw());
    this.listen();
  }

  // data: {rows: [{name, pin, wave, items}], end, gap: {from, to, text}}, all times in clocks. view: [from, to] to begin with.
  show(data, view) {
    this.data = data;
    this.mark = this.hover = null;
    this.canvas.setAttribute('aria-label', `${this.label}: ${data.rows.map((r) => (r.name === r.pin ? r.pin : `${r.name} on ${r.pin}`)).join(', ')}`);
    this.canvas.style.height = `${AXIS + data.rows.reduce((h, r) => h + ROOM + HIGH_LOW + (r.items ? BOX + 6 : 0), 0) + ROOM}px`;
    this.look(...view);
  }

  look(from, to) {
    const span = Math.min(Math.max(to - from, SMALLEST), this.data.end);
    this.from = Math.min(Math.max(from + (to - from - span) / 2, 0), this.data.end - span);
    this.to = this.from + span;
    this.draw();
  }

  // moves by hand: the caller can ask moved, so that a new run does not lose the place
  all() { this.moved = true; this.look(0, this.data.end); }
  pan(part) { this.moved = true; const d = part * (this.to - this.from); this.look(this.from + d, this.to + d); }
  zoom(factor, at = (this.from + this.to) / 2) { this.moved = true; this.look(at + (this.from - at) * factor, at + (this.to - at) * factor); }

  listen() {
    const { canvas } = this, fingers = new Map();
    let moved = false;
    const x = (e) => e.clientX - canvas.getBoundingClientRect().left;
    canvas.addEventListener('pointerdown', (e) => { fingers.set(e.pointerId, x(e)); moved = false; canvas.setPointerCapture(e.pointerId); });
    canvas.addEventListener('pointermove', (e) => {
      if (!this.data) return;
      const old = fingers.get(e.pointerId), now = x(e);
      this.hover = this.time(now);
      if (old === undefined) { this.draw(); return; }
      if (fingers.size === 1 && !moved && Math.abs(now - old) < 4) return;
      moved = true;
      const others = [...fingers].filter(([id]) => id !== e.pointerId);
      fingers.set(e.pointerId, now);
      if (others.length) {                                           // two fingers: what is under them stays under them
        const still = others[0][1], a = this.time(old), b = this.time(still), scale = (b - a) / (still - now || 1);
        if (scale > 0) this.look(b - (still - this.left) * scale, b + (this.left + this.width - still) * scale);
      } else this.pan((old - now) / this.width);
    });
    const up = (e) => {
      if (fingers.delete(e.pointerId) && !moved && e.type === 'pointerup' && this.data) {
        this.mark = this.mark === null ? this.time(x(e)) : null;
        this.draw();
      }
    };
    canvas.addEventListener('pointerup', up);
    canvas.addEventListener('pointercancel', up);
    canvas.addEventListener('pointerleave', () => { this.hover = null; this.draw(); });
    canvas.addEventListener('wheel', (e) => {                        // the plain wheel scrolls the page, as everywhere
      if (!this.data) return;
      if (e.ctrlKey || e.metaKey) this.zoom(1.002 ** e.deltaY, this.time(x(e)));
      else if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) this.pan((e.deltaX || e.deltaY) / this.width);
      else return;
      e.preventDefault();
    }, { passive: false });
    canvas.addEventListener('keydown', (e) => {
      const act = { ArrowLeft: () => this.pan(-.1), ArrowRight: () => this.pan(.1), '+': () => this.zoom(.7), '=': () => this.zoom(.7),
        '-': () => this.zoom(1 / .7), Home: () => this.pan(-1e9), End: () => this.pan(1e9), 0: () => this.all() }[e.key];
      if (act && this.data && !e.ctrlKey && !e.metaKey) { act(); e.preventDefault(); }
    });
  }

  time(x) { return this.from + (x - this.left) / this.width * (this.to - this.from); }

  text(t, step = 1) {                                                // a time in the unit that suits the whole recording
    const long = this.data.end > 20000 * US, value = t / US / (long ? 1000 : 1);
    return `${value.toFixed(Math.max(0, Math.ceil(-Math.log10(step / US / (long ? 1000 : 1)) - 1e-9)))} ${long ? 'ms' : '\u00B5s'}`;
  }

  draw() {
    const { canvas, data } = this, ratio = devicePixelRatio || 1, { width: w, height: h } = canvas.getBoundingClientRect();
    if (!data || !w) return;
    canvas.width = Math.round(w * ratio);
    canvas.height = Math.round(h * ratio);
    const g = canvas.getContext('2d'), css = getComputedStyle(canvas), color = (name) => css.getPropertyValue(`--${name}`).trim();
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    const small = `11px ${color('sans')}`, strong = `600 12px ${color('sans')}`, mono = `600 11px ${color('mono')}`;
    this.left = w < 500 ? 46 : 64;
    this.width = w - this.left - 1;
    const snap = (v) => Math.round(v * ratio) / ratio, X = (t) => this.left + (t - this.from) / (this.to - this.from) * this.width;
    const bar = (x0, y0, x1, y1) => g.fillRect(snap(x0), snap(y0), snap(x1) - snap(x0), snap(y1) - snap(y0));
    g.textBaseline = 'middle';

    // time
    const least = (this.to - this.from) / US * (w < 500 ? 100 : 110) / this.width, power = 10 ** Math.floor(Math.log10(least));
    const step = power * [1, 2, 5, 10].find((k) => k * power >= least) * US;
    g.font = small;
    g.textAlign = 'left';
    for (let t = Math.ceil(this.from / step) * step; t <= this.to; t += step) {
      g.fillStyle = color('line');
      bar(X(t), 0, X(t) + 1, h);
      g.fillStyle = color('soft');
      if (X(t) < w - 50) g.fillText(this.text(t, step), X(t) + 4, AXIS / 2);
    }

    // rows
    g.save();
    let y = AXIS;
    const middles = [];
    for (const row of data.rows) {
      y += ROOM;
      const high = y, low = y + HIGH_LOW;
      g.save();
      g.beginPath(); g.rect(this.left, 0, this.width + 1, h); g.clip();
      this.drawWave(row, X, bar, high, low, color, ratio);
      if (row.items) this.drawItems(g, row.items, X, low + 6, w, { mono, color, snap });
      g.restore();
      g.fillStyle = color('ink'); g.font = strong; g.textAlign = 'left';
      g.fillText(row.name, 0, row.name === row.pin ? high + HIGH_LOW / 2 : high + 6);
      if (row.name !== row.pin) { g.fillStyle = color('soft'); g.font = small; g.fillText(row.pin, 0, high + 21); }
      y = low + (row.items ? BOX + 6 : 0);
      middles.push([high, y]);
    }
    g.restore();

    // how far the second row is behind the first
    if (data.gap && X(data.gap.to) > this.left && X(data.gap.from) < w) {
      const [a, b] = [X(data.gap.from), X(data.gap.to)], top = middles[0][0], bottom = middles[1][1], at = middles[0][1] + ROOM / 2;
      if (a >= this.left && b - a > 6) {
        g.fillStyle = color('accent');
        bar(a, top - 4, a + 1, at + 4); bar(b, at - 4, b + 1, bottom);
        bar(a, at, b, at + 1);
        g.beginPath(); g.moveTo(b, at + .5); g.lineTo(b - 5, at - 3); g.lineTo(b - 5, at + 4); g.fill();
        g.font = strong; g.textAlign = 'left';
        g.fillStyle = color('panel'); g.fillRect(b + 4, at - 7, g.measureText(data.gap.text).width + 6, 15);
        g.fillStyle = color('accent'); g.fillText(data.gap.text, b + 7, at + 1);
      }
    }

    // mark and pointer
    g.fillStyle = color('accent');
    if (this.mark !== null && X(this.mark) >= this.left) bar(X(this.mark), AXIS, X(this.mark) + 1.5, h);
    if (this.hover !== null && X(this.hover) >= this.left) { g.fillStyle = color('soft'); bar(X(this.hover), AXIS, X(this.hover) + 1, h); }
    const fine = (this.to - this.from) / this.width;
    this.readout.textContent = this.hover === null || this.hover < this.from ? (this.mark === null ? '' : `mark at ${this.text(this.mark, fine)}`)
      : this.mark === null ? this.text(this.hover, fine) : `${this.text(Math.abs(this.hover - this.mark), fine)} from the mark`;
  }

  drawWave(row, X, bar, high, low, color, ratio) {
    const { wave } = row, g = this.canvas.getContext('2d'), end = X(this.to), n = wave.times.length;
    const line = color(row.pin.startsWith('ui') && !row.pin.startsWith('uio') ? 'soft' : 'accent');
    const column = (t) => Math.round(X(t) * ratio);
    let i = changesUntil(wave, this.from), level = wave.first ^ i & 1, x = this.left;
    while (x < end) {
      const next = i < n && wave.times[i] < this.to ? X(wave.times[i]) : end;
      if (level) { g.globalAlpha = .1; g.fillStyle = line; bar(x, high, next, low); g.globalAlpha = 1; }
      g.fillStyle = line;
      bar(x, level ? high : low, next + EDGE, (level ? high : low) + EDGE);
      if (next >= end) return;
      const here = column(wave.times[i]), from = i;                  // all changes that fall into the same pixel are one stroke
      while (i < n && column(wave.times[i]) === here) i++;
      bar(next, high, next + EDGE, low + EDGE);
      level ^= i - from & 1;
      x = next;
    }
  }

  drawItems(g, items, X, y, w, { mono, color, snap }) {
    g.font = mono;
    g.textAlign = 'center';
    for (const [i, item] of items.entries()) {
      const a = X(item.from), b = X(item.to);
      if (b < this.left || a > w) continue;
      const tone = item.wrong || item.tone === 'bad' ? 'bad' : item.tone === 'mark' ? 'mark' : 'soft';
      if (item.sign) {                                               // START and STOP have no length
        g.fillStyle = color('soft');
        g.fillRect(snap(a), y, 1, BOX);
        const start = item.sign === 'S', room = start ? X(items[i + 1]?.from ?? Infinity) - a : a - X(items[i - 1]?.to ?? -Infinity);
        if (room > 10) g.fillText(item.sign, a + (start ? 6 : -6), y + BOX / 2);
        continue;
      }
      const x0 = snap(a) + .5, wide = Math.max(snap(b) - x0 - 1, 1);
      g.fillStyle = color(tone === 'soft' ? 'box' : `${tone}-back`);
      g.fillRect(x0, y, wide, BOX);
      if (wide > 4) { g.strokeStyle = color(tone === 'soft' ? 'line-strong' : tone); g.lineWidth = 1; g.strokeRect(x0, y + .5, wide, BOX - 1); }
      const from = Math.max(x0, this.left), to = Math.min(x0 + wide, w), text = [item.text, item.text.split(' ')[0]].find((s) => g.measureText(s).width + 5 < to - from);
      if (text) { g.fillStyle = color(tone === 'soft' ? 'ink' : tone); g.fillText(text, (from + to) / 2, y + BOX / 2 + .5); }
    }
  }
}
