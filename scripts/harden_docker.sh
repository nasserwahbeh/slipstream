#!/bin/bash
# Harden with the official LibreLane container, from Windows Git Bash. Usage: harden_docker.sh <tag> [extra config json]
# The tree is copied into a Docker volume, so the Windows drive is not involved in the build.
set -e; TAG=${1:?tag}; IMG=ghcr.io/librelane/librelane:3.1.0rc1; export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/.."; V=ss_$TAG; docker volume create $V >/dev/null
wsl -d Ubuntu --cd "$(pwd -W)" -- bash scripts/pack.sh "$TAG" | docker run --rm -i -v $V:/w $IMG tar x -C /w
docker rm -f ssh_$TAG >/dev/null 2>&1 || true
docker run -d --name ssh_$TAG -v $V:/w -w /w $IMG sh -c "mkdir -p runs/wokwi; python3 -m librelane --pdk-root /w/pdk --pdk ihp-sg13cmos5l --run-tag wokwi --force-run-dir runs/wokwi --hide-progress-bar src/config_merged.json > /w/log.txt 2>&1; echo \$? > /w/rc" >/dev/null
echo "started ssh_$TAG"
