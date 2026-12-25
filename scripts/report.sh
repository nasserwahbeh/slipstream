#!/bin/bash
# Summary of a layout run: report.sh <tag>
. "$(dirname "$0")/image.sh"
docker run --rm -i -v "ss_${1:?tag}:/w" -w /w/runs/wokwi $IMG python3 - <<'PY'
import glob, json, os
steps = sorted(glob.glob('*-*'), key=lambda x: int(x.split('-')[0]))
print('last step', steps[-1], '| exit code', open('/w/rc').read().strip() if os.path.exists('/w/rc') else 'still running')
if os.path.exists('final/metrics.json'):
    m = json.load(open('final/metrics.json'))
else:
    m = json.load(open([f'{s}/state_out.json' for s in steps if os.path.exists(f'{s}/state_out.json')][-1]))['metrics']
wanted = ('timing__setup__ws', 'timing__hold__ws', 'timing__setup__tns', 'timing__hold__tns', 'setup_r2r__ws', 'hold_r2r__ws',
          'max_slew_violation', 'max_cap_violation', 'route__drc_errors', 'klayout__drc', 'illegal_overlap', 'lvs__', 'power_grid',
          'antenna__violating__nets', 'instance__count__stdcell', 'instance__utilization', 'power__total')
for k in sorted(m):
    if any(w in k for w in wanted) and 'iter' not in k:
        print(f'{k:75} {m[k]}')
PY
