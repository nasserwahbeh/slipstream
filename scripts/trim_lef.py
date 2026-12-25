#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Make macro/*.lef: the PDK's SRAM LEF with the Metal4 obstruction opened in the empty gap between each VDD! column and
the VDDARRAY! column above it. Nothing else changes: pins, size and every other obstruction stay as IHP ships them.

Why: the LEF calls that 6 um gap blocked, so OpenROAD's grid check reports each supply stripe crossing it as a short
(PSM-0043, then a fatal PSM-0069) although both ends are the same supply. Before opening a gap this script proves from the
PDK's GDS that it holds no Metal4, with 0.3 um to spare on both sides. That is what makes it safe: LVS knows the SRAMs only by
these files, and the DRC, which sees the real geometry, does not look at connections.
The same tool issue is described by the tickertape entry (github.com/215philadphia/tickertape-sram-smoke).

Usage: trim_lef.py <sram dir of the PDK> <output dir>   (needs the klayout Python module)"""
import re, sys
import klayout.db as k
src, out = sys.argv[1:3]; R4 = r'RECT ([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+)'
for n in ('512x32', '1024x16'):
    m = f'RM_IHPSG13_1P_{n}_c2_bm_bist'; t = open(f'{src}/lef/{m}.lef').read()
    ly = k.Layout(); ly.read(f'{src}/gds/{m}.gds'); d = ly.dbu; c = ly.top_cell()
    m4 = k.Region(c.begin_shapes_rec(ly.find_layer(50, 0))).merged(); box = lambda *v: k.Box(*(round(x / d) for x in v))
    col = lambda p: {(float(a), float(e)): (float(b), float(f)) for a, b, e, f in re.findall(R4, t[t.index('PIN ' + p):t.index('END ' + p)])}
    V, A = col('VDD!'), col('VDDARRAY!'); gaps = [(x0, y1, x1, A[x0, x1][0]) for (x0, x1), (_, y1) in V.items() if (x0, x1) in A]
    assert gaps and all((m4 & k.Region(box(a - .3, b + d, e + .3, f - d))).is_empty() for a, b, e, f in gaps), f'{n}: metal in a gap'
    obs = t.index('\n  OBS'); i = t.index('LAYER Metal4', obs); e = re.search(r'\n\s*(LAYER|END)', t[i:]).start() + i
    old = k.Region([box(*map(float, x)) for x in re.findall(R4, t[i:e])]); new = old - k.Region([box(*g) for g in gaps])
    rects = [q.bbox() for q in new.decompose_trapezoids_to_region().each()]
    assert (k.Region(rects) ^ new).is_empty()
    body = 'LAYER Metal4 ;' + ''.join(f'\n      RECT {b.left * d:g} {b.bottom * d:g} {b.right * d:g} {b.top * d:g} ;' for b in rects)
    open(f'{out}/{m}.lef', 'w', newline='\n').write(t[:i] + body + t[e:]); print(f'{m}: {len(gaps)} gaps proved empty and opened')
