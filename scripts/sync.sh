#!/bin/bash
# copy the repo to a native Linux folder: building on the Windows drive is slow
D=${1:-$HOME/ss}; S="$(cd "$(dirname "$0")/.." && pwd)"; mkdir -p "$D"
rsync -a --delete --exclude .git --exclude runs --exclude tt --exclude build --exclude sim_build "$S/" "$D/"
