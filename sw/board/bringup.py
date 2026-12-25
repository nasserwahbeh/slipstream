"""First steps with a real chip, on the Tiny Tapeout demo board (MicroPython, ttboard library).
Copy slipstream.py, this file and loopback.hex (python sw/ssasm.py sw/board/loopback.s -o loopback.hex) to the board.
Leave uio[0] unconnected; no wiring is needed. NOT YET RUN ON HARDWARE: the pin names follow Tiny Tapeout's documentation, so check them first."""
from slipstream import Slipstream, read_hex


def soft_spi(tt):
    ui, uo = tt.ui_in, tt.uo_out
    state = [4]

    def put(v):
        state[0] = v
        ui.value = v

    def xfer(data):
        out = bytearray()
        put(0)
        for b in data:
            r = 0
            for i in range(7, -1, -1):
                d = (b >> i & 1) << 1
                put(d)
                r = r << 1 | int(uo.value) & 1
                put(d | 1)
            put(0)
            out.append(r)
        put(4)
        return bytes(out)
    put(4)
    return xfer


def main(words=1024):
    from ttboard.demoboard import DemoBoard
    tt = DemoBoard.get()
    tt.shuttle.tt_um_nwahbeh_slipstream.enable()
    tt.clock_project_PWM(60_000_000)
    tt.reset_project(True)
    tt.reset_project(False)
    s = Slipstream(soft_spi(tt))
    bad = s.check(words)
    print('self test:', bad or 'ID and both memories good')
    if bad:
        return
    s.load(read_hex('loopback.hex'), {0: 0, 1: 12})
    ok = 0
    for v in range(0, 256, 5):
        s.push(0, v)
        ok += s.pop()[1] == v
    print('UART loopback through uio[0]:', ok, 'of 52 bytes good')


if __name__ == '__main__':
    main()
