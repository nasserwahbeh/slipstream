#!/bin/bash
# inside Ubuntu: unpack the run, make tt_submission with the official tool, pack the precheck and its Python packages
set -e; TAG=$1; COMMIT=${2:-unknown}; R=$PWD; D=$HOME/harden/$TAG; . scripts/env.sh; cd "$D"; rm -rf runs tt_submission; ln -sfn $HOME/asic/tt tt; tar xf "$R/build/$TAG/run.tar"
# the official wrapper writes these two files after LibreLane; the container run skips the wrapper, so do it here
PYTHONPATH=tt python - <<P
import json, sys
from tech import tech_map
from librelane_utils import write_pdk_json
c = json.load(open('runs/wokwi/resolved.json')); c['PDK_ROOT'] = '$PDK_ROOT'
write_pdk_json(tech_map['ihp-sg13cmos5l'], c, 'runs/wokwi/pdk.json')
json.dump({'app': 'Tiny Tapeout (local container run)', 'repo': '', 'commit': '$COMMIT', 'workflow_url': None}, open('runs/wokwi/final/commit_id.json', 'w'), indent=2)
P
python tt/tt_tool.py --create-tt-submission --pdk $PDK;
ls -la tt_submission; cp -r tt_submission "$R/build/$TAG/"; cp runs/wokwi/final/render/*.png "$R/build/$TAG/layout.png" 2>/dev/null || true
rm tt; tar chf "$R/build/$TAG/precheck_in.tar" tt_submission info.yaml -C $HOME/asic/tt precheck tech
