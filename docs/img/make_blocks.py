"""Draws docs/img/blocks.svg. Kept as code so the picture can be changed with the design."""
W, H = 880, 430; o = []
def box(x, y, w, h, t, s='', c='#e8f0fe', b='#3b6fd4', f=15):
    o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{c}" stroke="{b}" stroke-width="1.5"/>')
    ty = y + h / 2 + (5 if not s else -4); o.append(f'<text x="{x + w / 2}" y="{ty}" text-anchor="middle" font-size="{f}" font-weight="600">{t}</text>')
    if s: o.append(f'<text x="{x + w / 2}" y="{ty + 19}" text-anchor="middle" font-size="12.5" fill="#444">{s}</text>')
def arr(x1, y1, x2, y2, both=False):
    o.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#333" stroke-width="1.6" marker-end="url(#a)"{" marker-start=\"url(#b)\"" if both else ""}/>')
box(20, 30, 130, 60, 'Host SPI', 'loads programs'); box(190, 30, 190, 60, 'Program SRAM', '512 x 32'); box(420, 30, 190, 60, 'Data SRAM', '1024 x 16')
box(190, 130, 420, 70, 'Four threads, one pipeline', 'each gets every fourth clock, whatever the others do')
box(660, 130, 200, 70, 'Timed pin actions', 'fire on a tick or an edge'); arr(150, 60, 188, 60); arr(285, 90, 285, 128); arr(515, 92, 515, 128, True); arr(610, 165, 658, 165)
o.append('<text x="20" y="246" font-size="14" font-weight="600">Lane (two of these)</text>')
xs = [(20, 'Pin in', 'both clock edges'), (165, 'Clock recovery', 'Manchester, async'), (310, 'Symbol FIFO', '48 deep'), (455, 'Edit', 'flips chosen bits'), (600, 'Correction S', 'repairs checksum'), (745, 'Pin out', '')]
for i, (x, t, s) in enumerate(xs):
    box(x, 265, 115, 64, t, s, '#eaf7ee' if t != 'Correction S' else '#fff1dc', '#2f8f4e' if t != 'Correction S' else '#d08312', 13.5)
    if i: arr(x - 30, 297, x - 2, 297)
o.append('<path d="M 367 329 L 367 375 L 400 375" fill="none" stroke="#333" stroke-width="1.6" marker-end="url(#a)"/>'); o.append('<text x="408" y="380" font-size="13">bytes to a thread, so firmware can decide what to edit</text>')
arr(512, 200, 512, 263); o.append('<text x="522" y="236" font-size="13">edits: position, mask, value</text>')
svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="Segoe UI, Arial, sans-serif"><defs><marker id="a" markerWidth="9" markerHeight="9" refX="7" refY="4" orient="auto"><path d="M0 0L8 4L0 8z" fill="#333"/></marker><marker id="b" markerWidth="9" markerHeight="9" refX="1" refY="4" orient="auto"><path d="M8 0L0 4L8 8z" fill="#333"/></marker></defs><rect width="{W}" height="{H}" fill="#fff"/>' + ''.join(o) + '</svg>'
import os; open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'blocks.svg'), 'w', encoding='utf8').write(svg)
