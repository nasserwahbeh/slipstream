// SPDX-License-Identifier: Apache-2.0
// The menu: for every program what to queue, what to connect and how to read its pins. Then the two ways the page uses the chip.
import { HIGH, OUTSIDE } from './outside.js';
import { ethernetSignal, hex, MESSAGE, readEthernet, udpFrame, wave } from './signals.js';

// A frame as eth_port.s wants it: without checksum, two bytes per word, the first one low
const inMemory = (frame) => Array.from({ length: Math.ceil(frame.length / 2) - 2 }, (_, i) => hex(frame[2 * i + 1]) + hex(frame[2 * i])).join(' ');

// time is in microseconds, words and memory are hexadecimal, lanes is the register "lane owner" (SPEC section 7)
export const MENU = [
  { group: 'start here to write your own', programs: [
    { file: 'web/pulses.s', name: 'Pulses, in ten instructions', words: '3 5', outside: 'nothing', time: 60, decode: '',
      about: 'Three pulses, then five. Change the 60 to make them longer, or the words in the queue to get more of them.' },
  ] },
  { group: 'firmware: the protocols the chip was designed with', programs: [
    { file: 'firmware/uart.s', name: 'UART', words: '48 65 6C 6C 6F', outside: 'uo2-ui3', time: 2000, decode: 'uart uo2 115200 8N1, uart ui3 115200 8N1',
      about: 'Thread 0 sends the bytes, thread 1 receives them again over the wire. For MIDI set P to 1920 and F to 0, and read it at 31250 baud.' },
    { file: 'firmware/spi_controller.s', name: 'SPI controller', words: '9F A5 3C', outside: 'uo3-ui3', time: 100, decode: 'spi uo2 uo3 ui3 uo4 mode 0',
      about: 'Each byte is one transfer. Data out is wired to data in, so the same bytes come back. Set CPOL and CPHA to 1 for mode 3.' },
    { file: 'firmware/spi_target.s', name: 'SPI target', words: 'A5 5A', outside: 'spi', bytes: '9F 01', time: 100, decode: 'spi ui3 ui4 uo2 ui5 mode 0',
      about: 'Another device holds the clock. The program answers with the queued bytes and reports what it received.' },
    { file: 'firmware/i2c_controller.s', name: 'I2C controller', words: '9A0 810 8C3 A5E 9A0 810 9A1 0FF AFF', outside: 'i2c-memory', time: 400, decode: 'i2c uio0 uio1',
      about: 'Writes C3 5E into a small memory and reads both back. In each word the low byte is the data, bit 8 asks for a START and bit 9 for a STOP.' },
    { file: 'firmware/i2c_target.s', name: 'I2C target', words: '', outside: 'i2c-controller', time: 400, decode: 'i2c uio0 uio1',
      about: 'Here the chip is the memory: another device writes C3 5E into it and reads both back.' },
    { file: 'firmware/jtag.s', name: 'JTAG', words: '001F FFFF 0000 A5C3', outside: 'uo4-ui3', time: 100, decode: '',
      about: 'Two words for each job: 16 TMS bits and 16 TDI bits. TDI is wired to TDO, so the second word of each job comes back.' },
    { file: 'firmware/swd.s', name: 'SWD, the debug port of Arm chips', words: 'A5', outside: 'swd', time: 100, decode: '',
      about: 'Asks a target who it is. The answer is OK (1), then 1477 and 2BA0, then the parity bit.' },
    { file: 'firmware/onewire.s', name: '1-Wire', words: '200 CC BE FF FF', outside: '1-wire', time: 4000, decode: '',
      about: 'Resets the bus and reads a thermometer. The last two bytes are the temperature in sixteenths of a degree: 0191 is 25.06.' },
    { file: 'firmware/ws2812.s', name: 'WS2812 lights', words: '00FF 00FF 0000 0000 FF40 4040', outside: 'nothing', time: 200, decode: 'ws2812 uo2',
      about: 'Colours for four lights, three bytes each: green, red, blue. A long pulse is a 1, a short pulse a 0.' },
    { file: 'firmware/can_tx.s', name: 'CAN, sending', words: '23', memory: '1230 595F C000', outside: 'uo2-ui3', time: 250, decode: '',
      about: 'A frame with identifier 123 and the data CA FE. The program adds the checksum and the stuffed bits. Nobody else is on the bus, so nobody acknowledges: result 1.' },
    { file: 'firmware/usb_ls.s', name: 'USB low speed', words: '8018', memory: '96A1 0600', outside: 'usb', time: 80, decode: '',
      about: 'Asks device 5 for data. No device is connected, so the program reports FFFF: no reply.' },
    { file: 'firmware/uart_lane.s', name: 'UART with parity and CRC-16, in a lane', words: '11 06 00 01 12 34 100', lanes: 4, outside: 'uo2-ui3', time: 2000,
      decode: 'uart uo2 115200 8E1', about: 'A lane does the bit work and appends the checksum. The other lane receives: after the last byte it reports 8000 and the remainder 0, so the checksum is right.' },
    { file: 'firmware/modbus_rewrite.s', name: 'Modbus: force a value in flight', words: '', outside: 'modbus', bytes: '11 06 00 01 12 34 D7 ED', time: 2000,
      decode: 'uart ui3 115200 8E1, uart uo2 115200 8E1', about: 'A command to write 1234 passes through. It leaves half a bit later as 00FF, with the CRC-16 to match. Change VAL.' },
    { file: 'firmware/eth_port.s', name: 'Ethernet port, 10 Mbit/s', words: '3C', memory: inMemory(udpFrame('Hello')), lanes: 4, outside: 'uo2-ui3', time: 100, view: [12, 24], decode: 'ethernet uo2',
      about: 'Sends a frame from the data memory, adds the checksum and receives it again on the other lane. The host gets its length, 40 (64 bytes).' },
    { file: 'firmware/eth_rewrite.s', name: 'Ethernet: change bytes in flight', words: '', outside: 'ethernet', time: 120, view: [56, 61], decode: 'ethernet ui3, ethernet uo2',
      about: 'The program of part 1. It writes V0 to V3 over the bytes from offset WHERE on.' },
    { file: 'firmware/eth_tail.s', name: 'Ethernet: change a byte, any length', words: '', outside: 'ethernet', time: 120, view: [31, 39], decode: 'ethernet ui3, ethernet uo2',
      about: 'Holds the last 38 bits, so it can correct the checksum without knowing how long the frame is. Byte 20 becomes 5A.' },
    { file: 'firmware/eth_limit.s', name: 'Ethernet: stop an order above a limit', words: '', outside: 'ethernet', time: 120, view: [57, 64], decode: 'ethernet ui3, ethernet uo2',
      about: 'The order asks for 0100, which is above LIMIT. Its beginning has already left, so the program inverts one byte behind the price. The receiver finds the checksum wrong and drops the frame. Set LIMIT to 100 and the order passes.' },
  ] },
  { group: 'heldout: eight of a list of 20, drawn by a hash after the hardware was frozen', programs: [
    { file: 'heldout/hd44780.s', name: 'HD44780 text display', words: '028 201 148 169', outside: 'nothing', time: 3000, decode: '',
      about: 'Sets the display up, clears it and writes "Hi", four bits at a time.' },
    { file: 'heldout/lin.s', name: 'LIN', words: '212', outside: 'lin', bytes: 'CA FE A3', time: 5000, decode: 'uart uo2 19200, uart ui3 19200',
      about: 'Asks for the message 12 and gets two bytes and a checksum. The last word is 1 if the checksum is right. The long pause at the start is read as a byte without a stop bit.' },
    { file: 'heldout/nec.s', name: 'NEC infrared remote', words: '5A0C', outside: 'nothing', time: 70000, decode: '',
      about: 'Address 5A, command 0C, on a 38 kHz carrier. The message takes 68 ms, so this run takes a few seconds.' },
    { file: 'heldout/ps2_device.s', name: 'PS/2 keyboard', words: '1C', outside: 'nothing', time: 1500, decode: '',
      about: 'The key A, as a keyboard sends it: start bit, eight data bits, parity, stop bit.' },
    { file: 'heldout/rc5.s', name: 'RC5 infrared remote', words: '3175', outside: 'nothing', time: 27000, decode: '',
      about: 'Fourteen bits on a 36 kHz carrier: address 5, command 35.' },
    { file: 'heldout/dht22.s', name: 'DHT22 humidity sensor', words: '1', outside: 'dht22', time: 7000, decode: '',
      about: 'Wakes the sensor and measures its pulses. 0234 is 56.4 % humidity, 00E7 is 23.1 degrees, 1D is the checksum.' },
    { file: 'heldout/wiegand26.s', name: 'Wiegand card reader', words: '', outside: 'card', time: 9000, decode: '',
      about: 'A door card: facility 5A, card 3039, and 1 because both parity bits are right.' },
  ] },
];

// Loads a program and runs it for some clocks, or longer if the host needs more time to queue its words.
// setup: {queue: [words for each thread], memory, laneOwner, outside, bytes, clocks}.
// Between slices of the run it awaits step(part done); if that gives false, it stops.
// Returns {trace, full, zero, clocks, words: [{thread, value}], status, waiting: [how many words did not fit into the queues]}.
export async function run(chip, program, setup, step = async () => true) {
  const outside = OUTSIDE[setup.outside];
  chip.powerUp();
  outside.attach?.(chip);
  chip.play({ ...HIGH, ...outside.idle });
  chip.record();
  chip.load(program.words, program.entry, setup.laneOwner, setup.memory);
  const zero = chip.startedAt, end = zero + setup.clocks, waiting = setup.queue.map((q) => [...q]), words = [];
  const slice = Math.min(5000, Math.max(300, Math.round(setup.clocks / 100)));
  if (outside.signals) chip.play(outside.signals(zero, setup.bytes));
  const collect = () => {
    for (let i = 0; i < 8; i++) {                                    // what the queue can hold
      const w = chip.pop();
      if (!w) return;
      words.push(w);
    }
  };
  let talk = 0;                                                      // clocks that the host needed for its last words
  while (chip.clocks + talk < end) {
    const t = chip.clocks;
    waiting.forEach((q, thread) => { while (q.length && !chip.queueFull(thread)) chip.push(thread, q.shift()); });
    collect();
    talk = chip.clocks - t;
    chip.run(Math.max(0, Math.min(slice, end - chip.clocks)));
    if (!await step((chip.clocks - zero) / setup.clocks)) return null;
  }
  chip.run(Math.max(0, end - chip.clocks));
  const clocks = chip.clocks - zero;
  collect();
  const [status] = chip.read(2, 1);
  return { trace: chip.trace(), full: chip.traceFull, zero, clocks, words, status, waiting: waiting.map((q) => q.length) };
}

// Part 1: one frame through firmware/eth_rewrite.s, or through a copy that pays its correction 14 bytes too early, as in
// test/test_robust.py, alarm_misplaced.
export const misplaced = (source) => source.replace('big:    add r4, 14', 'big:    nop');

export function passFrame(chip, program, frame, seed = 1, bit = 6) {
  chip.powerUp(seed);
  chip.play(HIGH);
  chip.load(program.words, program.entry);
  const zero = chip.startedAt;
  chip.record();
  chip.play({ ui3: ethernetSignal(frame, zero + 600, bit) });
  chip.run(600 + 48 * (frame.length + 8) + 300);
  const lamp = chip.pin('uo1') === 1, alarms = chip.alarms(), report = chip.pop()?.value;
  const trace = chip.trace(), waves = { in: wave(trace, 'ui3', zero), out: wave(trace, 'uo2', zero) };
  const [came] = readEthernet(waves.in), [left] = readEthernet(waves.out);
  const late = (left?.bits ?? []).map((t, i) => t - came.bits[i]);
  return { came, left, waves, delay: [Math.min(...late), Math.max(...late)], lamp, alarms, report };
}
