#!/bin/bash
# summary of a docker hardening run: report.sh <tag>
MSYS_NO_PATHCONV=1 docker run --rm -v ss_$1:/w -w /w/runs/wokwi ghcr.io/librelane/librelane:3.1.0rc1 python3 -c '
import json,glob,os
d=sorted(glob.glob("*-*"),key=lambda x:int(x.split("-")[0]));print("last step",d[-1],"rc",open("/w/rc").read().strip() if os.path.exists("/w/rc") else "running")
f="final/metrics.json"
if not os.path.exists(f):
    c=[x+"/state_out.json" for x in d if os.path.exists(x+"/state_out.json")];m=json.load(open(c[-1]))["metrics"]
else: m=json.load(open(f))
for k in sorted(m):
    if any(q in k for q in ("timing__setup__ws","timing__hold__ws","timing__setup__tns","timing__hold__tns","max_slew_violation","max_cap_violation","route__drc_errors","lvs__total","antenna__violating__nets","instance__count__stdcell","instance__utilization","klayout__drc","illegal_overlap","setup_r2r__ws","hold_r2r__ws","power__total","lvs__","power_grid")) and "iter" not in k: print(f"{k:75} {m[k]}")'
