# Journal: what worked, what did not, what changed

Newest last. Every entry says what was expected, what happened, and what changed because of it.

## 2026-12-18
1. **My pitch had a hole.** Ethernet does not say where the checksum starts until the frame has ended, so "under two bits of delay" cannot work blindly. *Change:* the checksum correction can be released at **any** position after the edits (known from a length field, or inside padding), and a *tail* mode holds the last 38 bits when the length is unknown. Delay figures must always name the mode.
2. **Failure must be safe.** If firmware never releases the correction, the output frame differs from a valid one by exactly the pending correction, which is non-zero, so the receiver rejects it. This is now part of the property to prove.
3. **SRAM timing read from the PDK:** 6.7 ns clock-to-output at the slow corner for 512x32, 7.4 ns for 1024x16. Fits 16.67 ns only if it is registered at once. *Change:* four-stage, four-thread pipeline.
4. **Found by self-review, not by a test:** the host port prefetched the next queue word and so discarded an entry the host never read. An entry is now taken only when the host starts clocking it out.
5. **Core:** 600 random programs x 4,000 clocks match the reference model on every register, flag and pin. The first run had 3 of 64 mismatches, all from the test harness letting thread 0 reach lane instructions that the model does not cover.
6. **Live Ethernet rewrite worked on the first run** through the real top level: edited frames valid, a damaged frame stayed damaged, other ports untouched.
7. **Stress test failed and was right to:** clock recovery measured each edge from the previous one, which doubles jitter. With 16.7 ns sampling almost no margin was left. *Change:* a first-order phase-locked loop in quarter clocks. Cost: up to 2 clocks of extra delay.
8. **PLL tuning done by measurement, not taste.** Good frames out of 24 at each edge jitter:

   | Method | 5 ns | 9 ns | 12 ns | 14 ns |
   |---|---|---|---|---|
   | Edge to edge (first version) | 21 | 19 | 0 | - |
   | PLL, one sample per clock, rounding fixed | 24 | 23 | 0 | 0 |
   | PLL, both clock edges (chosen) | 24 | 24 | 24 | 24 |

   The first PLL was *worse* than no PLL in one drift direction, because the phase correction rounded down instead of to nearest.
9. **Delay corrected: 200 ns, 2.0 bit times**, measured by correlating input and output at the pads in simulation. The research report estimated 1.4 bits before the design existed. Use the measured number.
10. **First synthesis rejected the RTL:** one loop variable shared by four always blocks gave conflicting drivers. Simulation and Verilator had both accepted it. *Change:* `scripts/lint.sh` now also runs Yosys `check -assert`.
11. **Receive checksum was cleared while firmware was reading it.** It now keeps its value until the next frame starts.
12. **Host queue race found by the UART and I2C tests:** if an entry arrived between a "queue empty" header and its data word, the data word popped it and the host threw it away. Now an entry is taken only if the header the host saw was valid.
13. **The proofs found two races that no test had hit.** A configuration write could be accepted in the clock where a frame's first symbol was being produced, and again one clock earlier after the first fix. Writes are now refused from the clock that produces the first symbol.
14. **First full layout (t1): 60 MHz met at the slow corner with +1.66 ns, 0 routing errors, but the flow stopped on "power grid not connected".** Cause: the SRAM LEF marks a 6 um gap between the two supply columns as blocked, so each stripe crossing it is reported as a short. The PDK's GDS shows all 48 gaps are empty. *Change:* `scripts/trim_lef.py` proves each gap empty and opens only that part of the obstruction; power pins are untouched. Accepting the error by configuration would have been quicker and would also have hidden a real break.
15. **My mutation tester first reported "0 of 0 faults caught".** It had found no places to plant faults. It now refuses to run with fewer than 50.
16. **Fault injection, first round: 91 of 100 random RTL faults caught.** The nine survivors were the useful part. They showed that async transmit, the late-edit flag, the overflow flag and program-counter readback had no test at all. Each now has one (`test_more:uart_lane`, `test_more:flags`).
17. **CAN did not fit at first.** Nested subroutines needed about 116 clocks after the sampling point of a 120-clock bit. Doing the work for a bit while its edge is already armed made it fit. This is a firmware limit worth telling users about.
18. **Two bugs were in my test bench, not in the chip:** a USB peer whose first bit lasted two bit times (negative time rounded toward zero), and an I2C limit with zero margin (that one was also a real weakness in the firmware, now fixed).
19. **Multi-corner placement crashes LibreLane 3.1.0rc1 (STA-0103).** The first run met timing at every corner without it, so it is off.
20. **Held-out protocols:** the pool of 20 was committed first, then the SHA-256 of the frozen RTL chose eight. All eight work with no change to the hardware. First attempt: four passed, one test window was too short, and three runs were killed by my own 85 s limit on a busy machine. An NEC "failure" looked random until the log showed it had been stopped 2.5 us of simulated time before its end; three repeat runs passed.
21. **Second fault round, new seed: 89 of 100.** No better than the first, because fresh faults find fresh gaps. Survivors led to one new test and one new proof. Trying to break that proof showed that two survivors are in logic that can never run.
22. **Layout t4 is the first to pass the whole official flow:** LVS matches uniquely, both supplies fully connected, 0 routing errors, timing met at every corner. But slow-corner setup slack was only 0.20 ns and some SRAM outputs drove 0.16 pF against a characterised limit of 0.064 pF, so timing on those pins could not be fully trusted. *Change:* layout t5 with real margins for load, slew and setup.
23. **My own bring-up note was unsafe:** it wired a chip output to a pin that the demo board's microcontroller also drives. The self test now loops back through the chip's own pad.
24. **Final layout t5:** slow-corner setup slack rose from 0.20 to 2.52 ns, capacitance violations fell to 0, LVS matches, precheck 10 of 10.
25. **Clean-clone check:** scripts committed from Windows had lost their executable flag, so the documented commands failed for anyone else. Fixed.
