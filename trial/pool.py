#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Make the list for the second draw out of sigrok's protocol decoders, by rules that leave nothing to taste.

    git clone https://github.com/sigrokproject/libsigrokdecode && git -C libsigrokdecode checkout 71f4514
    python trial/pool.py libsigrokdecode > trial/pool.txt"""
import importlib
import pathlib
import sys
import types

KNOWN = {  # what this chip had already done, in firmware/ and in the first draw
    'am230x', 'can', 'i2c', 'ir_nec', 'ir_rc5', 'jtag', 'onewire_link', 'ps2', 'rgb_led_ws281x', 'spi', 'swd', 'uart', 'usb_signalling',
    'wiegand', 'ir_irmp',  # a wrapper for NEC, RC5 and other infrared codes
}  # fmt: skip

decoders = pathlib.Path(sys.argv[1]) / 'decoders'
sys.path.insert(0, str(decoders))
sys.modules['sigrokdecode'] = types.SimpleNamespace(Decoder=object, **{f'OUTPUT_{x}': 0 for x in ('ANN', 'PYTHON', 'BINARY', 'LOGIC', 'META')},
                                                    SRD_CONF_SAMPLERATE=0)
for folder in sorted(decoders.iterdir()):
    if not (folder / 'pd.py').exists():
        continue
    d = importlib.import_module(f'{folder.name}.pd').Decoder
    reads_wires = d.inputs == ['logic']                 # rule 1: not a layer above another decoder
    protocol = 'Util' not in d.tags                     # rule 2: not a counter or a bitrate meter
    fits = len(getattr(d, 'channels', ())) <= 8         # rule 3: at most eight wires that must be there
    if reads_wires and protocol and fits and folder.name not in KNOWN:      # rule 4: nothing the chip had already done
        print(folder.name)
