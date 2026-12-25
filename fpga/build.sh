#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Builds the bitstream for the Lattice ECP5 Evaluation Board with OSS CAD Suite alone: fpga/build.sh [seed]     -> fpga/out/slipstream.bit
set -e -o pipefail
cd "$(dirname "$0")"
mkdir -p out
S=../src
yosys -q -p "read_verilog -DSS_SIMMEM board/top.v board/pll.v $(ls rtl/*.v | tr '\n' ' ') $S/project.v $S/ss_core.v $S/ss_lane.v $S/ss_host.v $S/ss_mem.v
  synth_ecp5 -top top -json out/top.json; tee -o out/cells.txt stat"
nextpnr-ecp5 --um5g-85k --speed 8 --package CABGA381 --lpf board/ecp5_evn.lpf --freq 60 --seed "${1:-1}" --threads 8 \
  --timing-allow-fail --json out/top.json --textcfg out/top.config > out/route.log 2>&1
ecppack --compress out/top.config out/slipstream.bit
grep -E "TRELLIS_COMB:|TRELLIS_FF:|DP16KD:" out/route.log
awk '/Max frequency/ { line = $0 } END { print line; exit line !~ /PASS/ }' out/route.log
