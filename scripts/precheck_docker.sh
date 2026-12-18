#!/bin/bash
# Build the Tiny Tapeout submission folder from a finished docker run and run the official precheck on it.
# Usage (Windows Git Bash): precheck_docker.sh <tag>. Results land in build/<tag>/.
set -e; TAG=${1:?tag}; IMG=ghcr.io/librelane/librelane:3.1.0rc1; export MSYS_NO_PATHCONV=1; cd "$(dirname "$0")/.."
mkdir -p build/$TAG
docker run --rm -v ss_$TAG:/w -w /w $IMG tar c runs/wokwi/final runs/wokwi/resolved.json $(docker run --rm -v ss_$TAG:/w -w /w $IMG bash -c 'ls -d runs/wokwi/*yosys-synthesis runs/wokwi/pdk.json 2>/dev/null' | tr -d '\r') > build/$TAG/run.tar
wsl -d Ubuntu --cd "$(pwd -W)" -- bash scripts/submission.sh "$TAG"
docker run --rm -i -v ss_$TAG:/w $IMG tar x -C /w < build/$TAG/precheck_in.tar
docker run --rm -v ss_$TAG:/w -w /w/precheck $IMG bash -c 'export PDK_ROOT=/w/pdk PDK=ihp-sg13cmos5l PYTHONPATH=/w/pysite; python3 precheck.py --gds /w/tt_submission/*.gds --tech ihp-sg13cmos5l; echo "precheck exit code $?"' | tee build/$TAG/precheck.log | tail -n 40
docker run --rm -v ss_$TAG:/w -w /w/precheck $IMG tar c reports tech-files/../reports 2>/dev/null > build/$TAG/reports.tar || true
