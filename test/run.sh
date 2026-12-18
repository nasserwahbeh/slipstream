#!/bin/bash
# run cocotb modules in parallel, one build folder each: run.sh test_eth test_proto ...
cd "$(dirname "$0")"; rc=0; mkdir -p build
for m in "$@"; do ( k=${m//:/_}; rm -rf build/$k; mkdir -p build/$k; timeout ${LIMIT:-90} make SIM_BUILD=build/$k/sim COCOTB_RESULTS_FILE=build/$k/results.xml COCOTB_TEST_MODULES=${m%%:*} COCOTB_TEST_FILTER=$([[ $m == *:* ]] && echo ${m##*:}) ${GATES:+GATES=yes} > build/$k/log 2>&1; grep -q 'FAIL=0' build/$k/log && ! grep -q 'TESTS=0' build/$k/log && echo "PASS $m $(grep -o 'TESTS=.*SKIP=[0-9]*' build/$k/log)" || { echo "FAIL $m"; touch build/fail; grep -vE 'VVP|vpi' build/$k/log | tail -${TAILN:-25} | cut -c1-220; } ) & done; wait
if [ -e build/fail ]; then rm build/fail; exit 1; fi
