#!/bin/bash
# Pin-level tests on the post-layout gates. Usage: gl_test.sh <netlist.v> [module:test ...]
cd "$(dirname "$0")/.." || exit 1
. scripts/env.sh
cp "$1" test/gate_level_netlist.v || exit 1
shift
GATES=yes LIMIT=${LIMIT:-900} test/run.sh "$@"
