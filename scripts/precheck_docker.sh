#!/bin/bash
# Build the Tiny Tapeout submission folder from a finished docker run and run the official precheck on it.
# Usage (Windows Git Bash): precheck_docker.sh <tag>. Results land in build/<tag>/.
set -e; TAG=${1:?tag}; IMG=ghcr.io/librelane/librelane:3.1.0rc1; export MSYS_NO_PATHCONV=1; cd "$(dirname "$0")/.."
mkdir -p build/$TAG
docker run --rm -v ss_$TAG:/w -w /w $IMG tar c runs/wokwi/final runs/wokwi/resolved.json $(docker run --rm -v ss_$TAG:/w -w /w $IMG bash -c 'ls -d runs/wokwi/*yosys-synthesis runs/wokwi/pdk.json 2>/dev/null' | tr -d '\r') > build/$TAG/run.tar
wsl -d Ubuntu --cd "$(pwd -W)" -- bash scripts/submission.sh "$TAG" "$(git rev-parse HEAD)"
docker run --rm -i -v ss_$TAG:/w $IMG tar x -C /w < build/$TAG/precheck_in.tar
# The official action uses Python 3.11 plus Nix tools. Here: the Python 3.11 image, with the Nix store of the LibreLane image.
docker volume create ss_nix >/dev/null; docker run --rm -v ss_nix:/nix $IMG bash -c :; TP=$(docker run --rm $IMG bash -c 'echo $PATH')
REQ=$(wsl -d Ubuntu -- bash -c 'grep -v "^ *#" ~/asic/tt/precheck/requirements.txt' | tr -d '\r' | sed "s/.*/'&'/" | tr '\n' ' ')
printf 'FROM python:3.11-slim\nRUN apt-get update -qq && apt-get install -yqq libexpat1\nRUN pip install -q %s\n' "$REQ" | docker build -q -t ss_precheck - >/dev/null
cat > build/$TAG/pc_inner.sh <<'INNER'
export PATH=/usr/local/bin:/usr/bin:/bin:$TP PDK_ROOT=/w/pdk PDK=ihp-sg13cmos5l
python precheck.py --gds /w/tt_submission/*.gds --tech ihp-sg13cmos5l; echo "precheck exit code $?"
INNER
docker run --rm -e TP="$TP" -v ss_nix:/nix -v ss_$TAG:/w -v "$(pwd -W)/build/$TAG:/b" -w /w/precheck ss_precheck bash /b/pc_inner.sh 2>&1 | tee build/$TAG/precheck.log | tail -n 40
docker run --rm -v ss_$TAG:/w -w /w/precheck $IMG bash -c 'cat reports/results.md' > build/$TAG/precheck_results.md
