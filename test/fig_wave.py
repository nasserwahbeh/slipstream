"""Simulates one rewritten Ethernet frame and draws docs/img/rewrite.svg from the recorded pads. Run: test/run.sh fig_wave"""
import cocotb
from bench import *
from test_eth import frame, play, fcs_ok

@cocotb.test()
async def figure(dut):
    b = Bench(dut); b.ext[8] = 1; await b.up(); await b.load('eth_rewrite')
    f = frame(b'price=100; qty=7, nothing to see'); got, s, n0, st = await play(b, [f]); g = got[0]; assert fcs_ok(f) and fcs_ok(g) and g[50:54] == b'\xde\xad\xbe\xef'
    inp = b.inlog[n0:]; D = 12; t0 = (st[0] / TCK) - n0; W, X0 = 1000, 92
    def panel(y, first, n, title):
        a = t0 + (64 + 8 * first) * 6.0002; z = a + n * 48; k = (W - X0 - 16) / (z + D + 8 - a); x = lambda i: X0 + (i - a) * k; o = [f'<text x="10" y="{y - 30}" font-size="15" font-weight="600">{title}</text>']
        for row, (w, d, data, col, name) in enumerate(((inp, 2, f, '#3b6fd4', 'in'), (s, D + 2, g, '#d08312', 'out'))):
            yy = y + row * 74; o.append(f'<text x="10" y="{yy + 20}" font-size="14" font-weight="600" fill="{col}">{name}</text>'); p = []
            for i in range(int(a), int(z + D + 8)): p.append(f'{x(i):.1f},{yy + (4 if w[i] else 32)} {x(i + 1):.1f},{yy + (4 if w[i] else 32)}')
            o.append(f'<polyline points="{" ".join(p)}" fill="none" stroke="{col}" stroke-width="1.7"/>')
            for j in range(n):
                xa, xb = x(a + d - 2 + j * 48), x(a + d - 2 + (j + 1) * 48); ch = f[first + j] != g[first + j]
                o.append(f'<rect x="{xa + 1:.1f}" y="{yy + 38}" width="{xb - xa - 2:.1f}" height="19" rx="3" fill="{"#ffe3b8" if ch and row else "#eef1f5"}"/><text x="{(xa + xb) / 2:.1f}" y="{yy + 52}" text-anchor="middle" font-size="13">{data[first + j]:02X}</text>')
        return ''.join(o)
    body = panel(64, 49, 6, 'Bytes 49 to 54: four are replaced while they pass') + panel(264, len(f) - 5, 5, 'End of the frame: the checksum is corrected on the way')
    body += f'<text x="10" y="{430}" font-size="13" fill="#333">10 Mbit/s Manchester at the pads, 60 MHz clock, from simulation. The output runs {D} clocks (200 ns) behind the input.</text><text x="10" y="450" font-size="13" fill="#333">Orange bytes differ from the input. Both frames have a valid checksum.</text>'
    open(os.path.join(H, '..', 'docs', 'img', 'rewrite.svg'), 'w').write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} 466" font-family="Segoe UI, Arial, sans-serif"><rect width="{W}" height="466" fill="#fff"/>{body}</svg>')
