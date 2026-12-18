#!/usr/bin/env python3
"""Plant random small faults in the RTL and see whether the checks notice. test/mutate.py [count] [seed] [file]
A fault counts as caught if lint, the proofs, the lock-step comparison or any listed pin-level test fails."""
import concurrent.futures as cf, os, random, re, shutil, subprocess, sys
H = os.path.dirname(os.path.abspath(__file__)); R = H + '/..'; W = os.path.expanduser('~/ssmut')
OPS = [(r'(?<![<>=!&|])&&(?!&)', '||'), (r'\|\|', '&&'), (r'(?<![<>=!])==(?!=)', '!='), (r'!=', '=='), (r"\+ (\d+'d1)\b", r'- \1'), (r"- (\d+'d1)\b", r'+ \1'),
       (r"(\d+'d)(\d+)", lambda m: m[1] + str(int(m[2]) ^ 1)), (r"1'b0", "1'b1"), (r"1'b1", "1'b0"), (r'(?<=[ (])!(?=[a-z])', ''), (r'(?<=[ (])~(?=[a-z])', ''),
       (r'>=', '>'), (r' \^ ', ' | '), (r'(?<=if \()(?=[a-z])', '!'), (r'<= (?=[a-z]\w*;)', '<= ~')]
PIN = {'ss_lane.v': ['test_eth:rewrite', 'test_eth:tail', 'test_eth:port', 'test_eth:stress', 'test_proto:modbus', 'test_more:uart_lane', 'test_more:flags', 'test_more:gaps'],
       'ss_core.v': ['test_proto:uart', 'test_proto:i2c_controller', 'test_proto:spi_target', 'test_eth:port'], 'ss_host.v': ['test_proto:uart', 'test_eth:port', 'test_host', 'test_more:flags', 'test_more:gaps']}
def sites(f):
    s = open(f'{R}/src/{f}', encoding='utf8').read(); end = min([i for i in (s.rfind('`ifdef SS_PROVE_TIMING'), s.find('`ifdef SS_PROVE_CORE\n  // ----')) if i > 0] or [len(s)])
    out = []
    for pat, rep in OPS:
        for m in re.finditer(pat, s[:end]):
            ln = s.rfind('\n', 0, m.start()) + 1; line = s[ln:s.find('\n', ln)]
            if '//' in line[:m.start() - ln] or 'rst_n' in line and '!rst_n' in line or 'integer' in line or 'localparam' in line or '_unused' in line: continue
            out.append((m.start(), m.end(), m.expand(rep) if isinstance(rep, str) else rep(m), s.count('\n', 0, m.start()) + 1, line.strip()))
    return s, out
def sh(c, d, t=200):
    try: return subprocess.run(c, shell=True, cwd=d, capture_output=True, text=True, timeout=t).returncode
    except subprocess.TimeoutExpired: return 'hang'
def one(j):
    i, f, txt, m = j; d = f'{W}/{i}'; shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(R, d, ignore=shutil.ignore_patterns('build', 'sim_build', 'runs', '.git', 'gds')); a, b, new, ln, line = m
    open(f'{d}/src/{f}', 'w', encoding='utf8').write(txt[:a] + new + txt[b:]); tag = f'{f}:{ln} "{txt[a:b]}" -> "{new}"  | {line[:90]}'
    for name, c in ([('lint', 'scripts/lint.sh')] + ([('proof', f'sed -i "s#~/ssformal#~/ssmut/{i}/f#" formal/run.py; python formal/run.py prove_{"lane" if "lane" in f else "core"}')] if f != 'ss_host.v' else [])
                    + ([('lockstep', 'python test/cosim/cosim.py 16 1500 500')] if f == 'ss_core.v' else []) + [(t, f'LIMIT=150 test/run.sh {t}') for t in PIN[f]]):
        if sh(c, d) != 0: shutil.rmtree(d, ignore_errors=True); return tag, name
    shutil.rmtree(d, ignore_errors=True); return tag, None
if __name__ == '__main__':
    n, seed = (int(x) for x in (sys.argv[1:3] + ['40', '1'][len(sys.argv[1:3]):])); only = sys.argv[3:]
    rnd = random.Random(seed); pool = [(f, *sites(f)) for f in PIN if not only or f in only]; allm = [(f, t, m) for f, t, ms in pool for m in ms]
    assert len(allm) > 50, 'found too few places to plant a fault'
    js = [(i, *x) for i, x in enumerate(rnd.sample(allm, min(n, len(allm))))]; by = {}; live = []
    with cf.ThreadPoolExecutor(int(os.environ.get("WORKERS", 14))) as ex:
        for tag, k in ex.map(one, js):
            print(f'{k or "SURVIVED":10} {tag}', flush=True)
            by[k] = by.get(k, 0) + 1
            if k is None: live.append(tag)
    print(f'{len(js) - len(live)}/{len(js)} faults caught (from {len(allm)} possible); by {by}')
