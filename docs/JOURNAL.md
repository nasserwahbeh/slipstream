# Journal: what worked, what did not, what changed

Newest last. Every entry says what was expected, what happened, and what changed because of it.

## 2026-12-18
1. **My pitch had a hole.** Ethernet does not say where the checksum starts until the frame has ended, so "under two bits of delay" cannot work blindly. *Change:* the checksum correction can be released at **any** position after the edits (known from a length field, or inside padding), and a *tail* mode holds the last 38 bits when the length is unknown. Delay figures must always name the mode.
2. **Failure must be safe.** If firmware never releases the correction, the output frame differs from a valid one by exactly the pending correction, which is non-zero, so the receiver rejects it. This is now part of the property to prove.
3. **SRAM timing read from the PDK:** 6.7 ns clock-to-output at the slow corner for 512x32, 7.4 ns for 1024x16. Fits 16.67 ns only if it is registered at once. *Change:* four-stage, four-thread pipeline.
