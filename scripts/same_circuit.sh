#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Is the final netlist the same circuit as the RTL?   scripts/same_circuit.sh gds/netlist.v.gz [N]
# With N, also change one random gate of the netlist, N times over, and count how many of these changes the comparison reports.
# Needs OSS CAD Suite and the liberty file of the cells (LIB=..., or from the PDK). The two memories are black boxes, wired alike in both.
cd "$(dirname "$0")/.." || exit 1
[ -f ~/asic/oss-cad-suite/bin/yosys ] && PATH=$HOME/asic/oss-cad-suite/bin:$PATH
export scripts=$PWD/scripts
netlist=$(realpath "$1") lib=${LIB:-$(find -L "${PDK_ROOT:-$HOME/asic/pdk}" -name sg13cmos5l_stdcell_typ_1p20V_25C.lib 2>/dev/null | head -1)}
[ -f "$lib" ] || { echo "no liberty file: set LIB"; exit 1; }
d=$(mktemp -d) && trap 'rm -rf "${d:?}"' EXIT && cp "$lib" "$d/cells.lib" && cp src/{project,ss_core,ss_lane,ss_host,ss_mem,sram_bb}.v "$d" && cd "$d" || exit 1
zcat -f "$netlist" > netlist

simple="hierarchy -check -top tt_um_nwahbeh_slipstream; proc; flatten; memory; opt_expr; opt_clean; techmap; dffunmap; simplemap; opt_expr; opt_clean; splitnets -ports; clean"
yosys -q -p "read_verilog -sv project.v ss_core.v ss_lane.v ss_host.v ss_mem.v sram_bb.v; $simple; write_json rtl.json" > rtl.log 2>&1 & rtl=$!
yosys -q -p "read_verilog -sv sram_bb.v; read_verilog netlist; delete t:*_decap_* t:*_fill_* t:*_antennanp*
  read_liberty -overwrite -ignore_miss_func cells.lib; $simple; write_json gates.json" > gates.log 2>&1 || { tail -5 gates.log; exit 1; }
wait $rtl || { tail -5 rtl.log; exit 1; }

compare() {
  python3 "$scripts/same_circuit.py" rtl.json gates.json "rtl$1.blif" "gates$1.blif" $1 || return
  yosys-abc -q "cec rtl$1.blif gates$1.blif" 2>&1 | grep -oE "Networks are (NOT EQUIVALENT|equivalent)"
  rm "rtl$1.blif" "gates$1.blif"
}
compare | tee result
grep -qx 'Networks are equivalent' result || exit 1
[ "${2:-0}" = 0 ] && exit
export -f compare
seq "$2" | xargs -P $((($(nproc) + 2) / 3)) -I{} bash -c 'echo "{} $(compare {} 2>&1 | tail -1)"' > faults
echo "$(grep -vc 'Networks are equivalent' faults) of $2 changed gates reported; not: $(grep 'Networks are equivalent' faults | sort -n | cut -d' ' -f1 | xargs)"
