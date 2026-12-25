// SPDX-License-Identifier: Apache-2.0
// What can be connected to the chip: wires, signals and small models of devices. Each entry of OUTSIDE is
//   {name, attach(chip): after power-up, idle: signals from then on, signals(start, bytes): once the program has started,
//    bytes: true if the bytes can be chosen}
// start is the clock at which the program starts. A device is a function (clock, pins) that is called once per clock and returns
// 1 while it pulls uio0 low. pins holds uio[0..7] and, from bit 8 on, uo[0..7].
import { US } from './chip.js';
import { draw, ethernetSignal, MESSAGE, serialSteps, udpFrame } from './signals.js';

export const HIGH = { ui3: [[0, 1]], ui4: [[0, 1]], ui5: [[0, 1]], ui6: [[0, 1]], ui7: [[0, 1]] };         // inputs with nothing on them

const wire = (from, to = 'ui3') => ({ name: `A wire from ${from} to ${to}`, attach(chip) { chip.connect(from, to); } });
const device = (name, make) => ({ name, attach(chip) { chip.setDevice({ step: make() }); } });

const ones = (v) => { let odd = 0; for (; v; v >>>= 1) odd ^= v & 1; return odd; };                // 1 if the number of ones is odd

// Calls edge(level, clock) whenever a pin changes
function watch(bit, first, edge) {
  let last = first;
  return (clock, pins) => { const level = pins >> bit & 1; if (level !== last) { last = level; edge(level, clock); } };
}

function spiController(start, bytes) {                               // mode 0, 1 MHz
  const half = 30, sck = [], mosi = [], cs = [];
  let t = start + 20 * US;
  for (const b of bytes) {
    cs.push([t, 0]);
    for (let i = 7; i >= 0; i--) {
      mosi.push([t, b >> i & 1]);
      sck.push([t + half, 1], [t + 2 * half, 0]);
      t += 2 * half;
    }
    cs.push([t + half, 1]);
    t += 20 * US;
  }
  return { ui3: sck, ui4: mosi, ui5: cs };
}

// 400 kHz. Writes C3 5E into the memory at address 50h from 10h on, then reads both back. SDA is released wherever the memory answers.
function i2cController(start) {
  const sda = [], scl = [];
  let t = start + 10 * US;
  const bit = (level) => { sda.push([t + 15, level ? -1 : 0]); scl.push([t + 90, -1], [t + 150, 0]); t += 150; };
  const begin = () => { sda.push([t + 15, -1]); scl.push([t + 90, -1]); sda.push([t + 140, 0]); scl.push([t + 190, 0]); t += 190; };
  const end = () => { sda.push([t + 15, 0]); scl.push([t + 90, -1]); sda.push([t + 140, -1]); t += 300; };
  const byte = (v, last = 1) => { for (let i = 7; i >= 0; i--) bit(v >> i & 1); bit(last); };
  begin(); byte(0xA0); byte(0x10); byte(0xC3); byte(0x5E); end();
  begin(); byte(0xA0); byte(0x10); begin(); byte(0xA1); byte(0xFF, 0); byte(0xFF, 1); end();
  return { uio0: sda, uio1: scl };
}

function i2cMemory() {                                               // 256 bytes at address 50h, like a 24C02
  const memory = new Uint8Array(256).fill(0xFF);
  let sda = 1, scl = 1, state = 'idle', next = 'idle', bits = 0, byte = 0, out = 0, pointer = 0, enough = false, pull = false;
  return (clock, pins) => {
    const d = pins & 1, c = pins >> 1 & 1;
    if (c && scl && d !== sda) {                                     // START or STOP
      state = next = d ? 'idle' : 'address';
      bits = byte = 0;
      pull = false;
    } else if (c && !scl) {                                          // the clock rises: take a bit
      if (bits < 8) byte = byte << 1 | d; else enough = d === 1;
      bits++;
    } else if (!c && scl && state !== 'idle') {                      // the clock falls: change SDA
      if (bits === 8) {
        if (state === 'address') next = byte >> 1 !== 0x50 ? 'idle' : byte & 1 ? 'read' : 'pointer';
        if (state === 'pointer') { pointer = byte; next = 'write'; }
        if (state === 'write') memory[pointer++ & 255] = byte;
        pull = state !== 'read' && next !== 'idle';                  // acknowledge
      } else {
        if (bits === 9) {
          state = state === 'read' && enough ? 'idle' : next;
          bits = byte = 0;
          if (state === 'read') out = memory[pointer++ & 255];
        }
        pull = state === 'read' && !(out >> 7 - bits & 1);
      }
    }
    sda = d; scl = c;
    return pull ? 1 : 0;
  };
}

function swdTarget() {                                               // answers a read of register 0 with its identity
  let clk = 0, history = 0, reply = [], drive = 1;
  return (clock, pins) => {
    const c = pins >> 10 & 1;
    if (c && !clk) {                                                 // everything happens when the clock rises
      if (reply.length) drive = reply.shift();
      else {
        history = (history << 1 | pins & 1) & 0x1FF;                 // idle 0, start 1, port, read, two address bits, parity, stop 0, park 1
        if ((history & 0b110100011) === 0b010100001 && ones(history & 0b1111100) === 0) {
          const id = history & 0b1011000 ? 0 : 0x2BA01477, data = Array.from({ length: 32 }, (_, i) => id >>> i & 1);
          reply = [1, 0, 0, ...data, ones(id), 1];                   // OK, 32 bits, parity, then let go
          history = 0;
        }
      }
    }
    clk = c;
    return drive === 0 ? 1 : 0;
  };
}

function thermometer() {                                             // 1-Wire, like a DS18B20 at 25.0625 degrees
  const scratchpad = [0x91, 0x01, 0x4B, 0x46, 0x7F, 0xFF, 0x0F, 0x10, 0x25];
  let start = 0, look = -1, from = 0, until = 0, bits = 0, byte = 0, send = [];
  const line = watch(0, 1, (level, clock) => {
    if (clock > from && clock <= until + 2) return;                  // it was this device
    if (!level) {
      start = clock;
      if (send.length) { if (!send.shift()) [from, until] = [clock, clock + 30 * US]; } else look = clock + 30 * US;
    } else if (clock - start > 400 * US) {                           // a reset: answer that somebody is here
      [from, until] = [clock + 30 * US, clock + 150 * US];
      bits = byte = 0; look = -1; send = [];
    }
  });
  return (clock, pins) => {
    line(clock, pins);
    if (clock === look) {
      byte |= (pins & 1) << bits;
      if (++bits === 8) { if (byte === 0xBE) send = scratchpad.flatMap((b) => [0, 1, 2, 3, 4, 5, 6, 7].map((i) => b >> i & 1)); bits = byte = 0; }
    }
    return clock >= from && clock < until ? 1 : 0;
  };
}

function dht22() {                                                   // 56.4 % humidity, 23.1 degrees
  const data = [0x02, 0x34, 0x00, 0xE7, 0x1D], steps = [[1, 30 * US], [0, 80 * US], [1, 80 * US]];
  for (const b of data) for (let i = 7; i >= 0; i--) steps.push([0, 50 * US], [1, (b >> i & 1 ? 70 : 26) * US]);
  steps.push([0, 50 * US], [1, 0]);
  let start = 0, answer = [], pull = false;
  const line = watch(0, 1, (level, clock) => {
    if (answer.length) return;
    if (!level) start = clock; else if (clock - start > 800 * US) answer = draw(clock, steps);
  });
  return (clock, pins) => {
    line(clock, pins);
    while (answer.length && answer[0][0] <= clock) pull = !answer.shift()[1];
    return pull ? 1 : 0;
  };
}

function cardReader(start) {                                         // facility 90, card 12345: 50 us pulses, one every 300 us
  const facility = 90, card = 12345, zero = [], one = [];
  const bits = [ones(facility << 4 | card >> 12), ...[...(facility << 16 | card).toString(2).padStart(24, '0')].map(Number), ones(card & 0xFFF) ^ 1];
  bits.forEach((b, i) => {
    const t = start + (100 + 300 * i) * US;
    (b ? one : zero).push([t, 0], [t + 50 * US, 1]);
  });
  return { ui3: zero, ui4: one };
}

const serial = (name, bit, parity, delay) => ({ name, bytes: true, signals: (start, bytes) => ({ ui3: draw(start + delay * US, serialSteps(bytes, bit, parity)) }) });

export const OUTSIDE = {
  nothing: { name: 'Nothing: ui pins are high, uio pins are pulled up' },
  'uo2-ui3': wire('uo2'),
  'uo3-ui3': wire('uo3'),
  'uo4-ui3': wire('uo4'),
  serial: serial('Serial bytes into ui3, 115200 8N1', 60e6 / 115200, 'N', 20),
  modbus: serial('Modbus bytes into ui3, 115200 8E1', 60e6 / 115200, 'E', 20),
  lin: serial('LIN answer into ui3, 19200 baud, 2.6 ms after the start', 3125, 'N', 2600),
  spi: { name: 'SPI controller: clock ui3, data ui4, select ui5', bytes: true, idle: { ui3: [[0, 0]] }, signals: spiController },
  'i2c-controller': { name: 'I2C controller that writes C3 5E and reads it back', signals: i2cController },
  'i2c-memory': device('I2C memory at address 50h: SDA uio0, SCL uio1', i2cMemory),
  swd: device('Debug port of an Arm chip: clock uo2, data uio0', swdTarget),
  '1-wire': device('1-Wire thermometer on uio0', thermometer),
  dht22: device('DHT22 humidity sensor on uio0', dht22),
  usb: { name: 'USB socket, nothing plugged in: uio0 and uio1 pulled down', attach(chip) { chip.pullUps(0b11111100); } },
  card: { name: 'Card reader: ui3 pulses for 0, ui4 for 1', signals: cardReader },
  ethernet: { name: 'Ethernet frame into ui3, "price = 0100 ..."', signals: (start) => ({ ui3: ethernetSignal(udpFrame(MESSAGE), start + 10 * US) }) },
};
