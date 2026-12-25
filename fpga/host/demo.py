#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The demos, run from a PC. Needs Python 3.9 or newer and pyserial. The wiring is in fpga/README.md.
  python fpga/host/demo.py --port COM5 selftest
  python fpga/host/demo.py --port COM5 soak --seconds 60                    no wires
  python fpga/host/demo.py --port COM5 soak --wires --hours 8 --csv soak.csv
  python fpga/host/demo.py --port COM5 modbus --a COM6 --b COM7             one adapter: give the same port twice
  python fpga/host/demo.py --port COM5 i2c
  python fpga/host/demo.py --port COM5 ethernet                             then watch UDP port 5000 on the network port
  python fpga/host/demo.py --port COM5 limit                                the same port: only orders up to 99 may arrive
  python fpga/host/demo.py listen                                           a small receiver, if Wireshark is not at hand
"""
import argparse
import pathlib
import sys
import time
import zlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import board as B  # noqa: E402

FIRMWARE, FPGA = B.ROOT / 'firmware', B.ROOT / 'fpga' / 'firmware'
UNIT, REGISTER, FORCED = 0x11, 1, 0x00FF          # the constants in firmware/modbus_rewrite.s


# ------------------------------------------------------------------------------------------------ self test
def selftest(b, step=5):
    bad = b.chip.check()
    print('ID and both memories:', 'good' if not bad else bad)
    b.load(B.ROOT / 'sw' / 'board' / 'loopback.s')
    values, good = range(0, 256, step), 0
    for v in values:
        b.chip.push(0, v)
        good += b.chip.pop()[1] == v
    print(f'UART loopback through uio0: {good} of {len(values)} bytes good')
    return not bad and good == len(values)


# ------------------------------------------------------------------------------------------------ line rate, for hours
def soak(b, seconds, wires=False, bypass=False, csv=None, every=5):
    b.load(FIRMWARE / 'eth_rewrite.s')
    b.write(B.ID, 1)                              # clear the counters
    flags = B.RUN | B.DAMAGE | B.OTHER | (0 if wires else B.UI3_JUDGE | B.LISTEN_INSIDE) | (B.BYPASS if bypass else 0)
    b.judge(flags)
    log, start = open(csv, 'w') if csv else None, time.time()
    if log:
        log.write('seconds,' + ','.join(B.COUNTERS) + ',delay_min,delay_max\n')
    while True:
        time.sleep(min(every, max(.1, seconds - (time.time() - start))))
        c, d, now = b.counts(), b.delay(), time.time() - start
        print(f"{now:7.0f} s  sent {c['sent']}  good stayed good {c['ok_good']}  bad stayed bad {c['ok_bad']}  "
              f"FORGED {c['forged']}  lost {c['lost']}  wrong {c['wrong']}  missing {c['missing']}  delay {d[0]} to {d[1]} clocks")
        if log:
            log.write(','.join(map(str, [round(now), *c.values(), *d])) + '\n')
            log.flush()
        if now >= seconds:
            break
    b.judge(flags & ~B.RUN)
    time.sleep(.1)
    c, alarms = b.counts(), b.chip.alarms()
    print('alarm raised by the chip:', 'yes, for frames whose length field was damaged on the way in' if alarms else 'no')
    clean = not (c['forged'] or c['lost'] or c['wrong'] or c['missing'])
    return c, clean and c['ok_good'] > 0 and c['ok_bad'] > 0


# ------------------------------------------------------------------------------------------------ Modbus between two adapters
def crc16(data):
    c = 0xFFFF
    for x in data:
        c ^= x
        for _ in range(8):
            c = c >> 1 ^ (0xA001 if c & 1 else 0)
    return c.to_bytes(2, 'little')


def write_register(unit, register, value):
    f = bytes([unit, 6, register >> 8, register & 255, value >> 8, value & 255])
    return f + crc16(f)


def modbus_cases():
    """(what it is, bytes in, bytes that must come out)"""
    f = write_register(UNIT, REGISTER, 0x1234)
    address = f[:3] + bytes([f[3] ^ 0x40]) + f[4:]
    value = f[:5] + bytes([f[5] ^ 0x01]) + f[6:]
    edited = bytes([UNIT, 6, 0, REGISTER, FORCED >> 8, FORCED & 255])
    still_bad = bytes(x ^ y ^ z for x, y, z in zip(crc16(edited), crc16(value[:6]), value[6:]))
    other, unit = write_register(UNIT, 2, 0x1234), write_register(18, REGISTER, 0x1234)
    return [('write 0x1234 to register 1 of unit 17', f, write_register(UNIT, REGISTER, FORCED)),
            ('the same, damaged in the address', address, address),
            ('the same, damaged in the value', value, edited + still_bad),
            ('register 2, not ours', other, other),
            ('unit 18, not ours', unit, unit)]


def show(d): return d.hex(' ') + ('  CRC good' if len(d) > 2 and crc16(d[:-2]) == d[-2:] else '  CRC BAD')


def modbus(b, a, z):
    import serial
    b.load(FIRMWARE / 'modbus_rewrite.s')
    sender = serial.Serial(a, 115200, parity='E', timeout=.5)
    receiver = sender if z == a else serial.Serial(z, 115200, parity='E', timeout=.5)
    time.sleep(.2)
    receiver.reset_input_buffer()
    ok = True
    for name, sent, want in modbus_cases():
        sender.write(sent)
        got = receiver.read(len(sent))
        ok &= got == want
        time.sleep(.05)
        print(f'{name}\n   in  {show(sent)}\n   out {show(got)}   {"as expected" if got == want else "WRONG, expected " + show(want)}')
    return ok


# ------------------------------------------------------------------------------------------------ a real I2C chip
def i2c_scan(b, addresses=range(0x08, 0x78)):
    found = []
    for a in addresses:
        b.chip.push(0, 0xB00 | a << 1)            # START, address, release for the acknowledge, STOP
        if not b.chip.pop()[1] & 1:
            found.append(a)
    return found


def i2c_read(b, address, register, n):
    out = []
    for w in [0x900 | address << 1, 0x800 | register, 0x900 | address << 1 | 1] + [0xFF] * (n - 1) + [0xAFF]:
        b.chip.push(0, w)
        out.append(b.chip.pop()[1])
    if any(x & 1 for x in out[:3]):
        raise OSError('no answer from the chip at that address')
    return bytes(x >> 1 & 255 for x in out[3:])


def i2c(b):
    b.load(FIRMWARE / 'i2c_controller.s')
    found = i2c_scan(b)
    print('I2C devices at', [hex(x) for x in found] or 'none')
    for x in found:
        print(f'  {x:#x} registers 0 to 7:', i2c_read(b, x, 0, 8).hex(' '))
    return bool(found)


# ------------------------------------------------------------------------------------------------ a network port as the judge
def udp_frame(text, source='10.0.0.2', to='10.0.0.255'):
    """A broadcast frame without its checksum. The text starts at byte 42."""
    address = lambda s: bytes(map(int, s.split('.')))
    ip = bytes([0x45, 0]) + (28 + len(text)).to_bytes(2, 'big') + bytes([0, 1, 0, 0, 64, 17, 0, 0]) + address(source) + address(to)
    s = sum(int.from_bytes(ip[i:i + 2], 'big') for i in range(0, 20, 2))
    s = (s & 0xFFFF) + (s >> 16)
    s = (s & 0xFFFF) + (s >> 16)
    ip = ip[:10] + (0xFFFF - s).to_bytes(2, 'big') + ip[12:]
    udp = (5000).to_bytes(2, 'big') * 2 + (8 + len(text)).to_bytes(2, 'big') + bytes(2)
    f = b'\xff' * 6 + bytes([2, 0x53, 0x53, 0, 0, 1]) + b'\x08\x00' + ip + udp + text
    return f + bytes(max(0, 60 - len(f)))


REWRITE, LIMIT = ('eth_rewrite.s', dict(zip(('V0', 'V1', 'V2', 'V3'), b'0099'))), ('eth_limit.s', {'LIMIT': 99})


def ethernet_start(b, wires=False, program=REWRITE, **equ):
    name, values = program
    text = ''.join(p.read_text(encoding='utf8') for p in (FIRMWARE / name, FPGA / 'eth_send.s'))
    b.load(text, lane_owner=0b0100, **values, **equ)
    b.judge(0 if wires else B.UI3_UO5)


def ethernet_send(b, frame, damage=False):
    """The sender waits in the chip."""
    if damage:
        x = bytearray(frame + zlib.crc32(frame).to_bytes(4, 'little'))
        x[60] ^= 1
        frame = bytes(x)
    padded = frame + b'\0'
    b.chip.write(1, 0, [padded[i] | padded[i + 1] << 8 for i in range(0, len(frame), 2)])
    b.chip.push(1, len(frame) | (0x8000 if damage else 0))


def ethernet(b, seconds, wires=False):
    ethernet_start(b, wires)
    print('Sending "price = 0100". The chip changes it to "price = 0099" on the way out. Every fifth frame is damaged on purpose.')
    start, n, bad = time.time(), 0, 0
    while time.time() - start < seconds:
        n += 1
        damage = n % 5 == 0
        bad += damage
        ethernet_send(b, udp_frame(b'price = 0100, frame %06d, changed while it passed' % n), damage)
        b.chip.pop()                              # the rewriter's word: the frame has left
        if n % 20 == 0:
            print(f'{n} frames sent, {bad} of them damaged: the port must count {bad} errors and deliver {n - bad}')
        time.sleep(.05)
    return True


def limit(b, seconds, wires=False):
    ethernet_start(b, wires, LIMIT)
    print('Orders at prices from 90 to 109. The limit is 99: the port must deliver those up to 99 and count the others as errors.')
    start, n, stopped, right = time.time(), 0, 0, True
    while time.time() - start < seconds:
        price = 90 + n * 7 % 20
        n += 1
        ethernet_send(b, udp_frame(b'price = %04d, order %06d' % (price, n)))
        time.sleep(.02)
        told = b.chip.read(2, 1)[0] >> 8 & 15     # words in the host queue: one for each frame that the chip stopped
        right &= told == (price > 99) and (not told or b.chip.pop()[1] == 8)
        stopped += told
        if n % 20 == 0:
            print(f'{n} orders sent, the chip stopped {stopped}: the port must deliver {n - stopped}')
    return right


def listen():
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(('', 5000))
    print('waiting on UDP port 5000')
    while True:
        data, sender = s.recvfrom(2048)
        print(sender[0], data.rstrip(b'\0').decode(errors='replace'))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('what', choices='selftest soak modbus i2c ethernet limit listen'.split())
    p.add_argument('--port', help='serial port of the board')
    p.add_argument('--a', help='modbus: port that sends')
    p.add_argument('--b', help='modbus: port that receives')
    p.add_argument('--seconds', type=float, default=30)
    p.add_argument('--hours', type=float)
    p.add_argument('--csv', help='soak: write the counters to this file')
    p.add_argument('--wires', action='store_true', help='through the pins instead of inside the FPGA')
    p.add_argument('--bypass', action='store_true', help='soak: the judge without the chip, must end in FAIL')
    a = p.parse_args()
    if a.what == 'listen':
        return listen()
    if not a.port:
        p.error('--port is the serial port of the FPGA board')
    b = B.Board(a.port)
    b.open()
    seconds = a.hours * 3600 if a.hours else a.seconds
    ok = {'selftest': lambda: selftest(b),
          'soak': lambda: soak(b, seconds, a.wires, a.bypass, a.csv)[1],
          'modbus': lambda: modbus(b, a.a or a.b, a.b or a.a),
          'i2c': lambda: i2c(b),
          'ethernet': lambda: ethernet(b, seconds, a.wires),
          'limit': lambda: limit(b, seconds, a.wires)}[a.what]()
    print('PASS' if ok else 'FAIL')
    return 0 if ok else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit('stopped')
    except ImportError as e:
        sys.exit(f'ERROR: {e}. Install it with: python -m pip install pyserial')
    except (OSError, ValueError) as e:                # a closed port, a wrong bitstream
        sys.exit(f'ERROR: {e}')
