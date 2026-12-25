#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Makes web/index.html from the Verilog in src/ and the files in web/, and tests it.    web/build.sh [folder for what comes in between]
# Needs Linux, git, Python 3, Verilator and Icarus Verilog (OSS CAD Suite). Emscripten goes into $EMSDK if it is not there (1.6 GB).
set -euo pipefail
EMSCRIPTEN=7.0.5
export EMSDK=${EMSDK:-$HOME/asic/emsdk} EMSDK_QUIET=1 EMCC_CORES=${EMCC_CORES:-8}
cd "$(dirname "$0")/.."
if [ $# -gt 0 ]; then B=$1; mkdir -p "$B"; else B=$(mktemp -d); trap 'rm -rf "${B:?}"' EXIT; fi

if ! grep -qs "^\"\?$EMSCRIPTEN\"\?$" "$EMSDK/upstream/emscripten/emscripten-version.txt"; then
  [ -d "$EMSDK" ] || git clone --depth 1 --branch "$EMSCRIPTEN" https://github.com/emscripten-core/emsdk "$EMSDK"
  "$EMSDK/emsdk" install "$EMSCRIPTEN"
  "$EMSDK/emsdk" activate "$EMSCRIPTEN"
fi
source "$EMSDK/emsdk_env.sh"
verilator --version

# Verilog to C++. Registers without a reset get random values, see power_up() in sim.cpp. The memory model has delays of 0, which mean
# nothing here; test.mjs compares the result with Icarus Verilog.
M=test/sram_model/RM_IHPSG13_1P
verilator --cc -O3 --x-assign unique --x-initial unique --no-timing -Wno-lint -Wno-TIMESCALEMOD -Wno-STMTDLY -DFUNCTIONAL -DSIM --top-module tt_um_nwahbeh_slipstream --Mdir "$B/obj" \
  src/{project,ss_core,ss_lane,ss_host,ss_mem,sram_bb}.v ${M}_512x32_c2_bm_bist.v ${M}_1024x16_c2_bm_bist.v ${M}_core_behavioral_bm_bist.v

# C++ to WebAssembly. The hash is that of heldout/draw.py.
I=$(verilator --getenv VERILATOR_ROOT)/include
SHA=$(cat src/{project,ss_core,ss_host,ss_lane,ss_mem}.v | tr -d '\r' | sha256sum | cut -d ' ' -f 1)
"$EMSDK/upstream/emscripten/em++" -std=c++20 -O3 -flto -ffile-prefix-map="$I=verilator" -ffile-prefix-map="$B=." -DVERILOG="\"$SHA\"" -DVERILATOR=1 -DVM_COVERAGE=0 -DVM_SC=0 \
  -DVM_TIMING=0 -DVM_TRACE=0 -DVL_IGNORE_UNKNOWN_ARCH=1 -I"$B/obj" -I"$I" -I"$I/vltstd" web/sim.cpp "$B"/obj/*.cpp "$I"/verilated.cpp "$I"/verilated_threads.cpp \
  -sSTANDALONE_WASM=1 --no-entry -sALLOW_MEMORY_GROWTH=1 -sFILESYSTEM=0 -o "$B/chip.wasm"

"$EMSDK_NODE" web/pack.mjs "$B/chip.wasm" > "$B/index.html"
cp "$B/index.html" web/index.html
ls -l "$B/chip.wasm" web/index.html
"$EMSDK_NODE" web/test.mjs
