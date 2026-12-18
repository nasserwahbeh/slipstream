# How AI was used

An AI coding agent did most of the work in this repository: the research, the architecture, the RTL, the model, the firmware, the proofs, the tests and the first draft of these documents. Nasser Wahbeh set the goal, chose the direction and owns the submission.

Because the same author wrote the design and its checks, a shared misunderstanding could hide in both. These are the steps taken against that:

- **Outside judges where they exist:** zlib and scapy for Ethernet, published check values for CRCs, a published SETUP packet for USB, the I2C timing limits, the IEEE 1149.1 state diagram.
- **Proofs instead of examples** for the main claim, with 15 planted bugs that each make a proof fail.
- **Random faults in the RTL**, to measure what the tests would miss.
- **A draw nobody controls** for the held-out protocols.
- **A journal of failures**, including the author's own wrong claims.

Not covered: no person has yet reviewed the RTL line by line, and nothing has run on hardware.
