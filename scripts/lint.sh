#!/bin/bash
# Verilator warnings are errors; Yosys must find no conflicting drivers, loops, undriven nets or latches
set -e; cd "$(dirname "$0")/.."; . scripts/env.sh; V="src/project.v src/ss_core.v src/ss_lane.v src/ss_host.v src/ss_mem.v"
verilator --lint-only -Wall -Wno-DECLFILENAME --top-module tt_um_nwahbeh_slipstream $V src/sram_bb.v
yosys -q -p "read_verilog -sv $V src/sram_bb.v; hierarchy -top tt_um_nwahbeh_slipstream; proc; flatten; opt_clean; check -assert; select -assert-none t:\$dlatch t:\$adlatch"
echo "lint clean"
