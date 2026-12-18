#!/bin/bash
# harden the current tree with the official tools: scripts/harden.sh <tag>
set -e
. "$(dirname "$0")/env.sh"; T=$HOME/harden/${1:-dev}; mkdir -p "$T"
rsync -a --delete --exclude .git --exclude runs "$(cd "$(dirname "$0")/.." && pwd)/" "$T/"
cd "$T"; rm -rf runs; ln -sfn $HOME/asic/tt tt; [ -d .git ] || git init -q; git add -A >/dev/null 2>&1 || true
git -c user.name=build -c user.email=build@localhost commit -qm build >/dev/null 2>&1 || true
git remote get-url origin >/dev/null 2>&1 || git remote add origin https://github.com/example/slipstream
python tt/tt_tool.py --create-user-config --pdk $PDK && python tt/tt_tool.py --harden --pdk $PDK
