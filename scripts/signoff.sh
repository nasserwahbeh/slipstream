#!/bin/bash
# The lines of a finished layout run that show it is sound: signoff.sh <tag> > gds/signoff.txt
. "$(dirname "$0")/image.sh"
docker run --rm -i -v "ss_${1:?tag}:/w" -w /w/runs/wokwi $IMG python3 - <<'PY'
import glob, json, re
def lines(pattern, wanted):
    path = sorted(glob.glob(pattern))[-1]
    print(f'\n{path}')
    for line in open(path, encoding='utf8', errors='replace'):
        if re.search(wanted, line):
            print('   ', line.strip())
m = json.load(open('final/metrics.json'))
print('Extracted by scripts/signoff.sh from the LibreLane run. Times in ns, 60 MHz clock (16.67 ns).\n')
print(f"{'corner':24}{'setup slack':>12}{'hold slack':>12}{'slew':>6}{'load':>6}   (slack: worst path; slew and load: violations)")
for c in ('nom_slow_1p08V_125C', 'nom_typ_1p20V_25C', 'nom_fast_1p32V_m40C'):
    v = [m[f'{k}__corner:{c}'] for k in ('timing__setup__ws', 'timing__hold__ws', 'design__max_slew_violation__count', 'design__max_cap_violation__count')]
    print(f'{c:24}{v[0]:12.3f}{v[1]:12.3f}{v[2]:6}{v[3]:6}')
print()
for k in ('design__instance__count__stdcell', 'design__instance__utilization__stdcell', 'route__drc_errors', 'antenna__violating__nets', 'antenna__violating__pins',
          'design__critical_disconnected_pin__count', 'design__lvs_error__count', 'magic__illegal_overlap__count'):
    print(f'{k:45} {m[k]}')
lines('*-netgen-lvs/reports/lvs*.rpt', 'Final result|Circuits match|Netlists do not|Property errors')
lines('*-openroad-irdropreport/openroad-irdropreport.log', 'PSM-00|IR drop')
print('\ndesign__power_grid_violation__count', m['design__power_grid_violation__count'],
      '\n    counted right after the power grid is drawn, before the step that connects the two SRAMs; the lines above are the check of the finished layout')
PY
