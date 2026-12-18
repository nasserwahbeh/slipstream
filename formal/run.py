#!/usr/bin/env python3
"""Run every proof, then plant each bug and require the matching proof to fail. formal/run.py [filter]"""
import concurrent.futures as cf, os, re, shutil, subprocess, sys, time
H = os.path.dirname(os.path.abspath(__file__)); SRC = H + '/../src'; B = os.path.expanduser('~/ssformal')
LANE = 'read_verilog -sv -formal -DSS_PROVE ss_lane.v\nprep -top ss_lane\n'
TIM = 'read_verilog -sv -formal -DSS_PROVE_TIMING ss_lane.v\nread_verilog -sv -formal lane_timing.v\nprep -top lane_timing -flatten\n'
CORE = ('read_verilog -sv -formal -DSS_PROVE_CORE ss_core.v\nread_verilog -sv -formal ss_lane.v\nread_verilog -sv -formal free_mem.v\n'
        'prep -top ss_core -flatten\n')
TASKS = {'lane': ('prove', LANE, 'smtbmc yices', 2), 'timing': ('prove', TIM, 'smtbmc yices', 2), 'core': ('prove', CORE, 'smtbmc yices', 2),
         'reach': ('cover', LANE, 'smtbmc yices', 60)}
# Added to the lane only for the proof, so that the frozen RTL (and the draw seeded by its hash) stays as it is:
# an arbitrary byte accepted into the transmit queue comes out with the same value and in the same order.
BYTES = '''
`ifdef SS_PROVE
  (* anyseq *) wire bpick; reg btrk; reg [1:0] bpos; reg [7:0] bval;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) btrk <= 1'b0;
    else if (abort) btrk <= 1'b0;
    else if (!btrk) begin
      if (lput && lput_rdy && bpick) begin btrk <= 1'b1; bval <= lput_d; bpos <= tbn - {1'b0, tx_take}; end
    end else if (tx_take) begin if (bpos == 2'd0) btrk <= 1'b0; else bpos <= bpos - 2'd1; end
  always @* if (rst_n && btrk) begin
    border: assert (bpos < tbn && (bpos == 2'd0 ? tb0 : tb1) == bval);
  end
`endif
endmodule'''
BUGS = [  # name, task, file, original, replacement
 ('crc_uses_data_not_error', 'lane', 'ss_lane.v', "wire s_e  = fl ? S[31] : (m_tx ? b : e_bit);", "wire s_e  = fl ? S[31] : (m_tx ? b : (e_bit ^ (e_hit & b)));"),
 ('release_one_bit_short', 'lane', 'ss_lane.v', "flushing <= (width != 6'd1); flcnt <= width - 6'd1;", "flushing <= (width > 6'd2); flcnt <= width - 6'd2;"),
 ('release_wrong_bit', 'lane', 'ss_lane.v', "fl ? (S[31] ^ (m_tx && m_cinv))", "fl ? (S[30] ^ (m_tx && m_cinv))"),
 ('edit_while_releasing', 'lane', 'ss_lane.v', "fl ? (S[31] ^ (m_tx && m_cinv)) :", "fl ? (S[31] ^ e_bit ^ (m_tx && m_cinv)) :"),
 ('lock_one_clock_late', 'lane', 'ss_lane.v', "wire cfg_ok     = cfg_static && !busy;", "wire cfg_ok     = cfg_static && !active && !sy_v;"),
 ('fifo_overrun', 'lane', 'ss_lane.v', "wire       push = sy_v && !full && !clr;", "wire       push = sy_v && !clr;"),
 ('fifo_wrap', 'lane', 'ss_lane.v', "rp <= (rp == 6'd47) ? 6'd0", "rp <= (rp == 6'd46) ? 6'd0"),
 ('clear_forgets_s', 'lane', 'ss_lane.v', "        S <= 0; flushing <= 0; pe <= 0; opos <= 0;", "        flushing <= 0; pe <= 0; opos <= 0;"),
 ('byte_queue_both', 'lane', 'ss_lane.v', "if (tbn == 2'd1) tb0 <= lput_d;", "if (tbn == 2'd0) tb0 <= lput_d;"),
 ('byte_queue_value', 'lane', 'ss_lane.v', "else tb1 <= lput_d; tbn", "else tb1 <= ~lput_d; tbn"),
 ('edit_stalls_output', 'timing', 'ss_lane.v', "assign pop = !clr && (fill != 6'd0) &&", "assign pop = !clr && (fill != 6'd0) && !(e_drop) &&"),
 ('edit_ends_frame', 'timing', 'ss_lane.v', "&& !sy_v && (fc >= fin)", "&& !sy_v && (fc >= fin) && !eh_v"),
 ('write_wrong_thread', 'core', 'ss_core.v', "else if (we) rf[{t, wa}] <= wd;", "else if (we) rf[{t ^ {1'b0, &wa}, wa}] <= wd;"),
 ('mask_ignored', 'core', 'ss_core.v', "a_ob[k] != 3'd0 && mk16[16*k + {28'd0, a_pb[k]}]", "a_ob[k] != 3'd0"),
 ('flag_leak', 'core', 'ss_core.v', "if (op_alu) begin fz[t] <=", "if (op_alu) begin fz[xi[1:0]] <="),
]
def run(job):
    name, task, edit = job; d = f'{B}/{name}'; shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    files = {f: open(f'{SRC}/{f}', encoding='utf8').read() for f in ('ss_lane.v', 'ss_core.v')}
    files.update({f: open(f'{H}/{f}', encoding='utf8').read() for f in ('lane_timing.v', 'free_mem.v')})
    if task == 'lane': files['ss_lane.v'] = files['ss_lane.v'].rstrip()[:-len('endmodule')] + BYTES + '\n'
    if edit:
        f, a, b = edit
        if files[f].count(a) != 1: return name, task, f'PATCH DOES NOT APPLY ({files[f].count(a)})', 0
        files[f] = files[f].replace(a, b)
    mode, script, eng, depth = TASKS[task]
    open(d + '/t.sby', 'w').write(f'[options]\nmode {mode}\ndepth {depth}\n[engines]\n{eng}\n[script]\n{script}[files]\n' + '\n'.join(files) + '\n')
    for f, s in files.items(): open(f'{d}/{f}', 'w', encoding='utf8').write(s)
    t = time.time()
    try: r = subprocess.run(['sby', '-f', 't.sby'], cwd=d, capture_output=True, text=True, timeout=int(os.environ.get('LIMIT', 100)))
    except subprocess.TimeoutExpired: return name, task, 'TIMEOUT', time.time() - t
    m = re.search(r'DONE \((\w+)', r.stdout); st = m[1] if m else 'ERROR'
    why = sorted(set(re.findall(r'Assert failed in \w+: (?:\w+\.)?(\w+)', r.stdout))) or [x[-120:] for x in r.stdout.split('\n') if 'ERROR' in x or 'Unreached' in x][:3]
    return name, task, st + (' breaks: ' + ', '.join(why) if why else ''), time.time() - t
if __name__ == '__main__':
    flt = sys.argv[1] if len(sys.argv) > 1 else ''
    jobs = [(f'prove_{t}', t, None) for t in TASKS] + [(f'bug_{n}', t, (f, a, b)) for n, t, f, a, b in BUGS]
    bad = 0
    with cf.ThreadPoolExecutor(12) as ex:
        for n, t, s, dt in ex.map(run, [j for j in jobs if flt in j[0] or flt == j[1]]):
            good = s.startswith('PASS') if n.startswith('prove') else s.startswith(('FAIL', 'UNKNOWN'))
            bad += not good; print(f'{"ok  " if good else "BAD "} {n:32} {t:7} {dt:5.1f}s  {s}', flush=True)
    sys.exit(bad != 0)
