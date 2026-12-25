#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Run cocotb tests, each in its own process and build folder.
#   test/run.sh all                            every test of every test_*.py
#   test/run.sh trial                          the second draw, in ../trial; needs sigrok, see trial/judge.py
#   test/run.sh test_eth test_proto:uart       whole modules or single tests
# JOBS at a time (default: one per processor), LIMIT seconds each (300). GATES=yes: on the gates in gate_level_netlist.v
cd "$(dirname "$0")" || exit 1
export PYTHONPATH="$PWD:$PWD/../trial${PYTHONPATH:+:$PYTHONPATH}"
one() {
  k=${1//:/_}; d=build/$k; rm -rf "${d:?}"; mkdir -p "$d"
  if [[ $1 == *:* ]]; then export COCOTB_TEST_FILTER="[.]${1##*:}\$"; fi
  timeout "${LIMIT:-300}" make SIM_BUILD="$d/sim" COCOTB_RESULTS_FILE="$d/results.xml" COCOTB_TEST_MODULES="${1%%:*}" ${GATES:+GATES=yes} > "$d/log" 2>&1
  if grep -q 'FAIL=0' "$d/log" && ! grep -q 'TESTS=0' "$d/log"; then echo "PASS $1  ${SECONDS}s"; exit 0; fi
  echo "FAIL $1  ${SECONDS}s"; grep -vE 'VVP|vpi' "$d/log" | tail -n "${TAILN:-25}" | cut -c1-220; exit 1
}
export -f one
tests() { awk '/^@cocotb.test/ { t = 1; next } t && /^async def/ { t = 0; split($3, n, "("); f = FILENAME; gsub(/.*[/]|[.]py$/, "", f); print f ":" n[1] }' "$@"; }
[ "$1" = all ] && set -- $(tests test_*.py)
[ "$1" = trial ] && set -- $(tests ../trial/test_*.py)
[ $# -gt 0 ] || { echo "no tests found"; exit 1; }
printf '%s\n' "$@" | xargs -P "${JOBS:-$(nproc)}" -I{} bash -c 'one "$1"' _ {}
