#!/bin/bash
# write the design, the official tools and the PDK to stdout as a tar file
set -e; D=$HOME/harden/$1; mkdir -p "$D"; mkdir -p "$D/runs"; exec 3>&1 1>&2
rsync -a --delete --exclude .git --exclude runs --exclude tt ./ "$D/"; cd "$D"; . scripts/env.sh; ln -sfn "$HOME/asic/tt" tt
[ -d .git ] || git init -q; git add -A; git -c user.name=b -c user.email=b@localhost commit -qm b --allow-empty
git remote get-url origin >/dev/null 2>&1 || git remote add origin https://github.com/example/slipstream
python tt/tt_tool.py --create-user-config --pdk $PDK; rm tt
tar ch --exclude .git --exclude runs --exclude test . -C "$HOME/asic" --exclude precheck tt -C "$HOME/asic" pdk/ihp-sg13cmos5l pdk/ihp-sg13g2 >&3
