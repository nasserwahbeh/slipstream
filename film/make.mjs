// SPDX-License-Identifier: Apache-2.0
// Makes film.mp4. The signals in it come from the chip's Verilog, as compiled into web/index.html.
//   node film/make.mjs                     film.mp4, and loop.gif for the README (needs Chrome and ffmpeg; CHROME and FFMPEG name them)
//   node film/make.mjs 12.5 picture.png    one picture, second 12.5
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { assemble } from '../web/asm.js';
import { startChip } from '../web/chip.js';
import { misplaced, passFrame } from '../web/programs.js';
import { fcsRight, MESSAGE, udpFrame } from '../web/signals.js';
import { FILM, LOOP } from './scenes.js';

const path = (name) => fileURLToPath(new URL(name, import.meta.url));

// ---------------------------------------------------------------- the chip: a good frame, a damaged one, a faulty program, and an order above a limit
const chip = await startChip(Buffer.from(/id="chip">([^<]+)</.exec(readFileSync(path('../web/index.html'), 'utf8'))[1], 'base64'));
const read = (name) => readFileSync(path(`../firmware/${name}.s`), 'utf8').replaceAll('\r\n', '\n');
const source = read('eth_rewrite'), price = { V0: 0x30, V1: 0x30, V2: 0x39, V3: 0x39 };
function pass(program, change = () => {}, values = price, message = MESSAGE) {
  const frame = udpFrame(message);
  change(frame);
  const { came, left, waves, delay, lamp } = passFrame(chip, assemble(program, values), frame);
  return { came, left, waves, delay, lamp, inRight: fcsRight(came.bytes), outRight: fcsRight(left.bytes) };
}
const good = pass(source), hurt = pass(source, (f) => { f[65] ^= 1; }), wrong = pass(misplaced(source));
const [stopped, allowed] = [MESSAGE, MESSAGE.replace('0100', '0099')].map((message) => pass(read('eth_limit'), () => {}, { LIMIT: 99 }, message));
const says = (r) => String.fromCharCode(...r.left.bytes.slice(42, -4)), different = (a, b) => a.bytes.filter((v, i) => v !== b.bytes[i]).length;
// What the captions say
assert.deepEqual([good.inRight, good.outRight, good.lamp, says(good)], [true, true, false, MESSAGE.replace('0100', '0099')]);
assert.deepEqual([hurt.inRight, hurt.outRight, hurt.lamp, says(hurt)], [false, false, false, MESSAGE.replace('0100', '0099').replace('0250', '1250')]);
assert.deepEqual([wrong.inRight, wrong.outRight, wrong.lamp, different(wrong.left, good.left)], [true, true, true, 8]);      // the amount, and the checksum it kept
assert.deepEqual([stopped.inRight, stopped.outRight, different(stopped.left, stopped.came), stopped.left.bytes[57] ^ stopped.came.bytes[57]], [true, false, 1, 255]);
assert.deepEqual([allowed.inRight, allowed.outRight, allowed.lamp, different(allowed.left, allowed.came)], [true, true, false, 0]);
for (const { delay } of [good, stopped, allowed]) assert.deepEqual(delay, [12, 12]);

// ---------------------------------------------------------------- a browser to draw in
const chrome = process.env.CHROME ?? ['C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome', '/usr/bin/chromium'].find(existsSync);
const profile = mkdtempSync(join(tmpdir(), 'film-'));
const browser = spawn(chrome, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profile}`, '--no-first-run', 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe'] });
let log = '';
const address = await new Promise((resolve) => browser.stderr.on('data', (d) => { log += d; const m = /listening on (ws:\S+)/.exec(log); if (m) resolve(m[1]); }));
const socket = new WebSocket(address);
await once(socket, 'open');
const waiting = new Map();
let last = 0;
socket.addEventListener('message', ({ data }) => { const m = JSON.parse(data); waiting.get(m.id)?.(m); waiting.delete(m.id); });
const send = (method, params = {}, sessionId) => new Promise((resolve, reject) => {
  waiting.set(++last, (m) => (m.error ? reject(new Error(m.error.message)) : resolve(m.result)));
  socket.send(JSON.stringify({ id: last, method, params, sessionId }));
});
const { targetId } = await send('Target.createTarget', { url: 'about:blank' });
const { sessionId } = await send('Target.attachToTarget', { targetId, flatten: true });
async function evaluate(expression) {
  const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true }, sessionId);
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text);
  return r.result.value;
}
await evaluate(`(async () => {
  const { draw, FILM, LOOP } = await import(URL.createObjectURL(new Blob([${JSON.stringify(readFileSync(path('scenes.js'), 'utf8'))}], { type: 'text/javascript' })));
  const film = ${JSON.stringify({ good, hurt, wrong, stopped })}, canvas = new OffscreenCanvas(1920, 1080), context = canvas.getContext('2d');
  film.layout = new Image();
  film.layout.src = 'data:image/png;base64,${readFileSync(path('../docs/img/layout.png')).toString('base64')}';
  await film.layout.decode();
  globalThis.picture = async (t, loop) => {
    draw(context, film, t, loop ? LOOP : FILM);
    const bytes = new Uint8Array(await (await canvas.convertToBlob()).arrayBuffer());
    let s = '';
    for (let i = 0; i < bytes.length; i += 32768) s += String.fromCharCode(...bytes.subarray(i, i + 32768));
    return btoa(s);
  };
})()`);
const picture = async (t, loop = false) => Buffer.from(await evaluate(`picture(${t}, ${loop})`), 'base64');

// ---------------------------------------------------------------- the film
async function encode(name, scenes, rate, options) {
  const ffmpeg = spawn(process.env.FFMPEG ?? 'ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(rate), '-i', '-', ...options, path(name)], { stdio: ['pipe', 'inherit', 'inherit'] });
  const count = Math.round(scenes.at(-1)[1] * rate);
  for (let i = 0; i < count; i++) if (!ffmpeg.stdin.write(await picture(i / rate, scenes === LOOP))) await once(ffmpeg.stdin, 'drain');
  ffmpeg.stdin.end();
  assert.equal((await once(ffmpeg, 'close'))[0], 0, `${name}: ffmpeg failed`);
  console.log(`${name}: ${count} pictures, ${count / rate} seconds`);
}
if (process.argv.length > 3) {
  for (let i = 2; i + 1 < process.argv.length; i += 2) writeFileSync(process.argv[i + 1], await picture(Number(process.argv[i])));
} else {
  await encode('film.mp4', FILM, 30, ['-c:v', 'libx264', '-preset', 'slow', '-crf', '18', '-pix_fmt', 'yuv420p', '-movflags', '+faststart']);
  await encode('loop.gif', LOOP, 12.5, ['-filter_complex', 'scale=1000:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=64[p];[b][p]paletteuse=dither=none']);
}
socket.close();
browser.kill();
await once(browser, 'close');
rmSync(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
