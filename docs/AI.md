# How AI was used

An AI coding agent did most of the work in this repository: the research, the architecture, the RTL, the model, the firmware, the proofs, the tests and the first draft of these documents. Nasser Wahbeh set the goal, chose the direction and owns the submission.

Because the same author wrote the design and its checks, a shared misunderstanding could hide in both. These are the steps taken against that:

- **Outside judges where they exist:** sigrok's decoders for twelve protocols, zlib and scapy for Ethernet, published check values for CRCs, a published SETUP packet for USB, ten of the I2C timing limits, the IEEE 1149.1 state diagram.
- **Proofs instead of examples** for the main claim, with two solvers and 37 planted bugs that each make a proof fail.
- **Random faults in the RTL**, to measure what the tests would miss.
- **Reviewers who had not written the design.** Separate AI agents got the finished chip and the task to break it. They showed that the main claim was false as written and found eight faults in the lane. The [journal](JOURNAL.md) says what each led to.
- **A draw instead of a choice** for 20 protocols. For the first eight, the list, its order and the tests are the author's own. For the other twelve, the list and the decoders are sigrok's and a public random number picked.
- **A journal of failures**, including the author's own wrong claims.

Not covered: no person has yet reviewed the RTL line by line, and nothing has run on hardware.
