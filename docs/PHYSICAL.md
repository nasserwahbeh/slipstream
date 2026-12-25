# Physical design

> This page describes the layout of 18 December. The RTL was corrected since then, and the layout of the corrected version is being built.

Final layout `t5`: 8x4 tiles (1724.16 x 710.64 um), IHP SG13CMOS5L, LibreLane 3.1.0rc1, PDK `e73adb40`, Tiny Tapeout tools for shuttle `ttihp27a`.

![Layout](img/layout.png)

## Sign-off

| Check | Result |
|---|---|
| Tiny Tapeout precheck (includes full KLayout DRC) | **10 of 10 pass** ([results](../gds/precheck_results.md)) |
| Layout matches netlist (LVS) | Circuits match uniquely, 0 differences |
| Supplies, including both SRAMs | All shapes on VPWR and VGND connected |
| Routing and antenna errors | 0 and 0 |
| Standard cells | 41,596, filling 56% of the cell area |
| SRAM | 512 x 32 (program), 1024 x 16 (data) |

## Timing at 60 MHz (16.67 ns)

With 0.25 ns clock uncertainty and 5% derating, from the extracted layout:

| Corner | Setup slack | Hold slack |
|---|---|---|
| Slow, 1.08 V, 125 C | **+2.52 ns** | +0.58 ns |
| Fast, 1.32 V, -40 C | +7.15 ns | +0.09 ns |

The slow corner would allow about 70 MHz. 60 MHz is the target because it gives exactly three clocks per half bit of 10 Mbit/s Ethernet and the demo board can produce it.

No capacitance violations. One net has a slow edge at the slow corner (3.59 ns against a limit of 2.51 ns). Its delay is included in the timing above.

Pad inputs are treated as asynchronous, because each passes at least two flip-flops before use (`src/slipstream.sdc`). Power has not been measured with real activity, so no figure is claimed.

## The SRAM power problem, and why the fix is safe

The SRAM's LEF (its simplified outline) marks a 6 um gap between two supply columns as blocked. Every power stripe crossing it is then reported as a short, and the flow stops.

`scripts/trim_lef.py` checks all 48 gaps in the PDK's real layout, shows that each is empty with 0.3 um to spare, and opens only those gaps. Power pins are unchanged. LVS and the precheck's DRC then run on the real geometry. The supply check can therefore stay switched on and would still catch a real break.

## What helped

| Change | Slow-corner setup | Electrical flags |
|---|---|---|
| First complete layout (t4) | +0.20 ns | 58 |
| Margins for load, slew and setup (t5) | **+2.52 ns** | 2, both on one net |

## Repeat it

On Windows with Docker and WSL: `scripts/harden_docker.sh t5`, then `scripts/precheck_docker.sh t5`. On GitHub the standard `gds` workflow runs the same tools.
