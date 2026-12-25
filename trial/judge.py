# SPDX-License-Identifier: Apache-2.0
"""Hands the recorded pins to sigrok's own decoders. Needs sigrok-cli (Debian and Ubuntu have it), and in SIGROKDECODE_DIR the
decoders of commit 71f4514: git clone https://github.com/sigrokproject/libsigrokdecode"""
import os
import subprocess
import tempfile

CLOCK = 60_000_000


def sigrok(record, decoder, wires, rows, options=None, every=1, slower=1):
    """What the decoder reads, one text per annotation.

    record   Bench.rec: one word per clock, bit 0-7 = uio[0..7], bit 8-13 = uo[2..7]
    wires    {the decoder's name of a wire: bit in record}
    rows     annotation classes to return, as sigrok names them
    every    use only every n-th clock
    slower   the simulation ran this many times too fast"""
    pins = list(wires.values())
    data = bytes(sum((word >> pin & 1) << i for i, pin in enumerate(pins)) for word in record[::every])
    rate, rest = divmod(CLOCK, every * slower)
    assert not rest and len(pins) <= 8
    spec = ':'.join([decoder] + [f'{name}={i}' for i, name in enumerate(wires)] + [f'{k}={v}' for k, v in (options or {}).items()])
    with tempfile.NamedTemporaryFile(suffix='.bin') as f:
        f.write(data)
        f.flush()
        r = subprocess.run([os.environ.get('SIGROK_CLI', 'sigrok-cli'), '-i', f.name, '-I', f'binary:numchannels=8:samplerate={rate}',
                            '-P', spec, '-A', f'{decoder}={":".join(rows)}'], capture_output=True, text=True)
    assert r.returncode == 0 and not r.stderr.strip(), r.stderr
    return [line.split(': ', 1)[1].strip().strip('"') for line in r.stdout.splitlines()]
