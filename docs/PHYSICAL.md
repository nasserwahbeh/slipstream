# Physical design

Final layout `t6`: 8x4 tiles (1724.16 x 710.64 um), IHP SG13CMOS5L, LibreLane 3.1.0, PDK `e73adb40`, Tiny Tapeout tools for shuttle `ttihp27a`.

![Layout](img/layout.png)

## Sign-off

| Check | Result |
|---|---|
| Tiny Tapeout precheck (includes full KLayout DRC) | **10 of 10 pass** ([results](../gds/precheck_results.md)) |
| Layout matches netlist, supplies included (LVS) | Circuits match uniquely, 0 differences. Standard cells and the SRAMs are compared as closed boxes |
| Supplies, including both SRAMs | All shapes on VPWR and VGND connected |
| Routing and antenna errors | 0 and 0 |
| Standard cells | 42,462, filling 57% of the cell area |
| SRAM | 512 x 32 (program), 1024 x 16 (data) |

[gds/signoff.txt](../gds/signoff.txt) has the lines from the tool reports behind this table and the next one.

## Timing at 60 MHz (16.67 ns)

With 0.25 ns clock uncertainty and 5% derating, from the extracted layout:

| Corner | Setup slack | Hold slack |
|---|---|---|
| Slow, 1.08 V, 125 C | **+3.62 ns** | +0.46 ns |
| Typical, 1.20 V, 25 C | +6.68 ns | +0.20 ns |
| Fast, 1.32 V, -40 C | +7.16 ns | +0.05 ns |

The slow corner would allow about 76 MHz. 60 MHz is the target because it gives exactly three clocks per half bit of 10 Mbit/s Ethernet and the demo board can produce it.

No slew or load limit is exceeded at any corner. The hold slack at the fast corner is thin, but it already includes the uncertainty and the derating.

Pad inputs are treated as asynchronous, because each passes at least two flip-flops before use (`src/slipstream.sdc`). Power has not been measured with real activity, so no figure is claimed.

## The SRAM power problem, and why the fix is safe

The SRAM's LEF (its simplified outline) marks a 6 um gap between two supply columns as blocked. Every power stripe crossing it is then reported as a short, and the flow stops.

`scripts/trim_lef.py` checks all 48 gaps in the PDK's real layout, shows that none holds any Metal4, with 0.3 um to spare, and opens only those gaps. Power pins are unchanged. This check is what makes the change safe, because the later ones would not find a wrong gap for certain: LVS knows the SRAMs only by their outline, and the precheck's DRC, which does see the real geometry, looks at widths and distances, not at connections. The supply check can stay switched on and would still catch a real break.

Three of LibreLane's checks do not stop the build ([src/config.json](../src/config.json)). Each has a substitute:

- **Power grid violations:** the summary lists 12,665. It counts them right after the grid is drawn, before the step that connects the two SRAMs. The check on the finished layout finds every shape connected.
- **Magic's DRC is off,** because it reports errors inside the SRAMs. The precheck runs KLayout's full DRC on the final layout.
- **Overlaps found by Magic** are no error, because it knows the SRAMs only by their outline. It found none.

## What helped

| Change | Slow-corner setup | Slew and load limits exceeded |
|---|---|---|
| First complete layout (t4) | +0.20 ns | 58 |
| Margins for load, slew and setup (t5, 18 December) | +2.52 ns | 2, both on one net |
| Corrected RTL, LibreLane 3.1.0 instead of its release candidate (t6) | **+3.62 ns** | 0 |

The last step changed two things at once, so it is not known which of them gave the gain.

## Repeat it

On Windows with Docker and WSL: `scripts/harden_docker.sh t6` (it works in the background; wait until the container `ssh_t6` has stopped), `scripts/precheck_docker.sh t6`, then `scripts/signoff.sh t6`. On GitHub the standard `gds` workflow runs the same tools. The layout that goes to the shuttle is the one GitHub builds. For commit `9a84b8d` its layout file and netlist were byte for byte those in [gds/](../gds/).
