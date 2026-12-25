#!/bin/bash
# Random frames through one lane, judged by a reference written from the specification.
#   test/lane/run.sh [configurations per job] [first seed]       RTL=<file> tests another ss_lane.v
cd "$(dirname "$0")" || exit 1
n=${1:-1500}; seed=${2:-1}; out=$(mktemp -d); trap 'rm -r "${out:?}"' EXIT
verilator --cc --exe --build -j 8 -O3 --x-assign fast --x-initial fast -Wno-fatal -CFLAGS "-O2 -std=c++17 -I$PWD" --top-module ss_lane \
  --Mdir "$out/obj" -o lane_fuzz "$(realpath "${RTL:-../../src/ss_lane.v}")" "$PWD/lane_fuzz.cpp" > "$out/build.log" 2>&1 || { grep -i error "$out/build.log" | head; exit 1; }
ulimit -v 1000000                                # a faulty lane must not eat the whole machine
for kind in manchester async send live; do
  for s in 0 1 2; do { timeout 100 "$out/obj/lane_fuzz" $kind "$n" $((seed + s)) || echo "FAIL $kind, seed $((seed + s))"; } > "$out/$kind.$s.txt" & done
done
wait
grep -h FAIL "$out"/*.txt | head -12
awk '/^ / { k = $0; sub(/^ *[0-9]+ /, "", k); if (!(k in c)) o[++m] = k; c[k] += $1 } END { for (i = 1; i <= m; i++) printf "%8d %s\n", c[o[i]], o[i] }' "$out"/*.txt
if grep -q FAIL "$out"/*.txt; then echo "lane fuzz: FAIL"; exit 1; else echo "lane fuzz: PASS"; fi
