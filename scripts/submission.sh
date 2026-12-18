#!/bin/bash
# inside Ubuntu: unpack the run, make tt_submission with the official tool, pack the precheck and its Python packages
set -e; TAG=$1; R=$PWD; D=$HOME/harden/$TAG; . scripts/env.sh; cd "$D"; rm -rf runs tt_submission; ln -sfn $HOME/asic/tt tt; tar xf "$R/build/$TAG/run.tar"
python tt/tt_tool.py --create-tt-submission --pdk $PDK; python tt/tt_tool.py --create-png --pdk $PDK || true
ls -la tt_submission; cp -r tt_submission "$R/build/$TAG/"; cp gds_render.png "$R/build/$TAG/" 2>/dev/null || true
P=$HOME/asic/pysite314; [ -d $P ] || ~/.local/bin/uv pip install -q --python-version 3.14 --python-platform x86_64-manylinux_2_28 --only-binary :all: --target $P -r tt/precheck/requirements.txt
rm tt; tar chf "$R/build/$TAG/precheck_in.tar" tt_submission info.yaml -C $HOME/asic/tt precheck tech -C $HOME/asic --transform 's/^pysite314/pysite/' pysite314
