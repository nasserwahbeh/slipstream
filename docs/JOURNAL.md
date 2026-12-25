# Journal: what worked, what did not, what changed

Newest last. Every entry says what was expected, what happened, and what changed because of it. An AI agent wrote it while it did most of the work ([AI.md](AI.md)): *I* is the agent.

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

## 2026-12-24 and 25: trying to break it

Two independent reviews of the RTL, one search for earlier work, and an attack on the main claim. The attack was the most useful day of the project.

26. **The headline claim was false.** It said: "A firmware bug can lose a frame, but it cannot forge one." The proof behind it (`A xor B = S`) was right; the sentence said more than the proof. Two one-instruction changes to the Ethernet program break it:
    - Pay the correction 14 bytes too early: the frame leaves with a *valid* checksum and four wrong bytes nobody named. No flag was raised.
    - Never pay it: a frame damaged in exactly the bits that are overwritten leaves valid. A flag was raised, but the program could clear it.

    *Change:* the claim is now a **promise plus an alarm** (SPEC section 6). The lane raises the alarm when a correction is still owed at the end, when a frame goes on after it was paid, or when anything that came in is dropped. The host port keeps it, and no instruction can clear it. Nine flip-flops in all: three per lane and three in the host port.
27. **The new promise is proved for every program**, which the old one could not be. The proof ran out of time with one solver and takes three seconds with two others. Both now run every time. Ten new planted bugs, all caught.
28. **The lane had no random test of its own.** The reviewer wrote one and found eight faults in transmit and at the end of frames that no test of mine had touched:
    - A checksum that did not fill whole characters never ended, and the host could not stop it.
    - Two short messages in a row were sent as one, with a valid checksum over both. The shipped UART program did this.
    - Tail mode did not work on asynchronous lines.
    - The marker for the end of a frame could be missing, so a program could wait for ever.

    *Change:* all fixed, and the lane now has a fuzzer with its own reference (`test/lane/`): every output bit, cell length, flag and alarm of about 31,500 random frames.
29. **The host port could write a program word to the wrong place.** If all four threads ran, the write waited without a word and its address changed underneath it. The existing comparison left the host port out, so nothing could notice. *Change:* refused at once, proved, and the lock-step comparison now has a random host.
30. **The board driver broke on the second program.** Loading Ethernet and then the UART left the lane driving the UART's pin. *Change:* the driver runs a 28-word clean-up program first (`sw/board/clean.s`).
31. **The assembler accepted wrong text**, for example `.org 64 + 8` as 64. *Change:* 36 faulty programs that it must refuse, and 50,000 random instructions against a second encoder.
32. **The draw could no longer be repeated once the RTL changed**, because it hashed the current files. *Change:* it hashes the frozen commit. Every later change to the hardware is listed with its reason in `heldout/CHANGES.md`.
33. **I counted my own protocols wrong.** The README said 12. There are 11, and they are now named.
34. **A planted fault ate the computer.** One faulty lane sent for ever, the fuzzer recorded all of it, and Linux killed processes at 7.6 GB. The results of that run could not be trusted and were thrown away. *Change:* memory limits, and at most four proofs at a time.
35. **A third reviewer checked every sentence of the documents** against the chip and found fourteen that were wrong, too strong or without evidence. *Change:* each was corrected, or made true:
    - *"USB, device 0.8% off frequency"* was never tested. The test forgot to pass the clock error to its model, and with it the firmware failed: one jump went to the wrong label. Both fixed; it now works up to 1.5% either way.
    - *"Every I2C timing limit"* was seven of them. The target moved its data 1.08 us after the clock, the limit is 0.9. It now decides while the clock is still high and moves 0.35 to 0.38 us after it, and the test checks ten limits.
    - *The proofs said nothing* about parity, about the registers behind the edit stage, about the wire between the alarm and the host port, or about a thread configuring a lane it does not own. Two faults in those places passed every check I had. Now proved, with six more planted bugs.
    - *Ethernet between two real ports* would have lost its link, because nobody sent link pulses. The rewriter now sends one every 16 ms of silence, without an extra pin: it switches the lane off for 0.6 us. Frames that begin at that moment still arrive whole.
36. **I first explained two uncaught faults away as harmless.** Side by side with the correct lane, one was: 144,000 frames without a difference. The other showed when a frame ended after less than one bit of silence, a setting the specification forbids. It now says so in the specification instead of in my head.
37. **Two more rounds of fault injection,** 100 new faults each: 93 and 95 were caught at first. Seven of the twelve survivors were gaps in my tests, closed since. Four change nothing that matters, and one needs a setting that the specification forbids.
38. **The chip runs on an FPGA board in simulation.** `fpga/` holds a build for a Lattice board at the real 60 MHz, with a judge that sends frames at line rate and checks every bit. It has not been loaded into a board yet.
39. **A third round of fault injection caught 93 of 100, no better than the first.** I had expected the closed gaps to show. Each round lands in places no earlier one touched: this time a register nobody read back, what a lane tells a thread that does not own it, and chip select rising right after the last bit. *Change:* two new tests, two extended ones, and no claim that the tests are complete.
40. **The corrected chip came out faster than the old one,** although it has more logic: 3.62 ns to spare at the slow corner instead of 2.52, and no load or slew limit exceeded. LibreLane's version changed in the same step, so I cannot say which of the two did it.
41. **The first run of all checks on GitHub failed three times over, never because of the chip.** One proof needed more time than I allowed on their slower machines, the scripts were not marked as executable, and two installations of cocotb met. My own computer had hidden all three. *Change:* the `checks` workflow, which now passes from a clean checkout.
42. **The second draw: twelve of twelve,** no change to the hardware. The list was sigrok's, the pick a public random number that came after the last push, the judge sigrok's decoders. What I did not expect: the judge is lenient. A Miller message with bits 1 % too long, an infrared burst one carrier period too long and an RFID gap longer than the data sheet allows were all read as if nothing were wrong. *Change:* every test also measures the times at the pins.
43. **The chip runs in a browser,** from the same Verilog. Its author, a separate AI agent, tried every program and found one that no test had ever run: `usb_ls_host.s`, an early draft whose bits were 44 to 48 clocks long instead of 40. *Change:* removed. `usb_ls.s`, which the tests do cover, is right.
44. **The Ethernet program knew only the frames of its own demo.** A reviewer sent ordinary network traffic through it. It took every frame for IPv4 with UDP: a TCP segment and a fragment with 5000 at the right place were edited, and IPv6 raised a false alarm. The chip had done what it was told. *Change:* the program checks what it has before it edits, and a test sends it ARP, IPv6, ICMP, TCP, VLAN tags, fragments and more, which must pass bit for bit and without an alarm. The judge of the FPGA version had the same blind spot: its messages had a random number where IPv4 says which protocol follows, so the corrected program rightly left them alone and four tests failed. It now sends real UDP, and one frame in four is of a kind that must pass untouched.
45. **A use that I had overlooked:** stopping a message that has already begun to leave. `eth_limit.s` reads the price of an order as it passes and spoils the frame behind it if the price is above a limit. It needs no new hardware. It does on purpose what the promise forbids, so the alarm reports it. The first version flipped one bit. But one bit is also what noise on the line damages most often: an order that arrived with just that bit wrong would have left repaired and valid. *Change:* it inverts a whole byte, and the test sends orders that were damaged there.
46. **The final gates are proved equal to the source,** which until then only tests supported. The way there had three false results:
    - The first tool reported "0 unproven" because nothing had been selected.
    - My own script then said "not equivalent", twice over: I had two states of the host port swapped, and the RTL leaves open what the lane's queue gives at positions from 48 up, which it never reaches. That is now part of the proof.
    - The control reported only 167 of 200 changed gates. The other 33 changes, an OR into an XOR, make no difference where both inputs are never 1. With changes that always alter the gate it is 100 of 100.
47. **GitHub built the layout again, and the file is byte for byte the same.** What was checked here therefore holds for the layout that would go to the factory.
48. **Reviewers of the documents and of the second draw** found almost thirty places that were wrong, too strong or incomplete, among them a command that did not work as written. They planted sixteen faults in the twelve drawn protocols, and two got through: a fan output that drove its pin high, and a pause between two NFC messages that was far too short. *Change:* corrected, and both faults are caught now.
49. **The script for the first power-up had never run,** although the data sheet said that it had, in simulation. Only the driver below it had. *Change:* a test runs the script itself, down to each pin write, with a stand-in for Tiny Tapeout's library. It worked as it was.
