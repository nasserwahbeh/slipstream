#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Every check except the layout, in about seven minutes with 32 threads. Exit code 0 means that all of them passed.
cd "$(dirname "$0")/.." || exit 1
. scripts/env.sh
rc=0
check() { echo "== $1"; shift; "$@" || { rc=1; echo "FAILED: $*"; }; }
lint() { scripts/lint.sh 2>&1 | tail -n 1 | grep -x "lint clean"; }
check "lint" lint
check "proofs, each with two solvers, and planted bugs" python formal/run.py
check "assembler against an independent encoder" python test/asm_fuzz.py
check "random programs and host traffic: model against RTL" python test/cosim/cosim.py "${SEEDS:-400}" 4000
check "random frames through a lane" test/lane/run.sh "${FRAMES:-1500}"
check "tests at the pins" test/run.sh all
if [ -d "$SIGROKDECODE_DIR" ]; then check "second draw, read by sigrok" test/run.sh trial; else echo "== second draw: skipped, see trial/judge.py for what it needs"; fi
if command -v node > /dev/null; then check "browser version against Icarus Verilog" node web/test.mjs; else echo "== browser version: skipped, needs Node.js"; fi
[ $rc = 0 ] && echo "ALL CHECKS PASSED" || echo "SOMETHING FAILED"
exit $rc
