#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Simulates the complete board design, one process per test. The PC side is the same Python that talks to the real board.
#   fpga/sim/run.sh [test ...]        JOBS at a time (4), LIMIT seconds each (600)
cd "$(dirname "$0")" || exit 1
mkdir -p build
iverilog -g2012 -DSS_SIMMEM -s tb -o build/tb.vvp tb.v ../board/top.v ../rtl/*.v ../../src/{project,ss_core,ss_lane,ss_host,ss_mem}.v || exit 1
PYGPI_PYTHON_BIN=$(cocotb-config --python-bin); export PYGPI_PYTHON_BIN
one() {
  d=build/$1; rm -rf "${d:?}"; mkdir -p "$d"; cd "$d" || exit 1
  COCOTB_TEST_MODULES=test_fpga COCOTB_TEST_FILTER="[.]$1\$" COCOTB_TOPLEVEL=tb TOPLEVEL_LANG=verilog PYTHONPATH=../.. \
    timeout "${LIMIT:-600}" vvp -M "$(cocotb-config --lib-dir)" -m "$(cocotb-config --lib-name vpi icarus)" ../tb.vvp > log 2>&1
  if grep -q 'PASS=1 FAIL=0' log; then echo "PASS $1  ${SECONDS}s  $(grep -oE '>> .*' log | tr '\n' ' ')"; exit 0; fi
  echo "FAIL $1  ${SECONDS}s"; grep -vE 'VVP|vpi' log | tail -n 15 | cut -c1-200; exit 1
}
export -f one
# shellcheck disable=SC2046
[ $# = 0 ] && set -- $(awk '/^@cocotb.test/ { t = 1; next } t && /^async def/ { t = 0; split($3, n, "("); print n[1] }' test_fpga.py)
printf '%s\n' "$@" | xargs -P "${JOBS:-4}" -I{} bash -c 'one "$1"' _ {}
