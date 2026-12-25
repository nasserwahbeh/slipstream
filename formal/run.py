#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run every proof with two different solvers, then plant each bug and require the matching proof to fail.

    formal/run.py [filter]          prove, bug, a task name or part of a job name

The properties stand at the end of the RTL files, inside `ifdef SS_PROVE*. docs/VERIFICATION.md says in words what they mean."""
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.expanduser('~/ssformal')
READ = 'read_verilog -sv -formal '
SOLVERS = 'bitwuzla', 'boolector'

TASKS = {  # name: (mode, depth, files, script)
    'lane': ('prove', 2, ['src/ss_lane.v'], f'{READ}-DSS_PROVE ss_lane.v\nprep -top ss_lane'),
    'reach': ('cover', 60, ['src/ss_lane.v'], f'{READ}-DSS_PROVE ss_lane.v\nprep -top ss_lane'),
    'timing': ('prove', 2, ['src/ss_lane.v', 'formal/lane_timing.v'],
               f'{READ}-DSS_PROVE_TIMING ss_lane.v\n{READ}lane_timing.v\nprep -top lane_timing -flatten'),
    'core': ('prove', 2, ['src/ss_core.v', 'src/ss_lane.v', 'formal/free_mem.v'],
             f'{READ}-DSS_PROVE_CORE ss_core.v\n{READ}ss_lane.v\n{READ}free_mem.v\nprep -top ss_core -flatten'),
    'host': ('prove', 14, ['src/ss_host.v'], f'{READ}-DSS_PROVE ss_host.v\nprep -top ss_host'),
}

BUGS = [  # name, task, file, original, replacement
    # the checksum correction
    ('crc_uses_data_not_error', 'lane', 'ss_lane.v', 'wire s_e  = fl ? S[31] : (m_tx ? b : e_bit);', 'wire s_e  = fl ? S[31] : (m_tx ? b : (e_bit ^ (e_hit & b)));'),
    ('release_one_bit_short', 'lane', 'ss_lane.v', "flushing <= (width != 6'd1); flcnt <= width - 6'd1;", "flushing <= (width > 6'd2); flcnt <= width - 6'd2;"),
    ('release_wrong_bit', 'lane', 'ss_lane.v', 'fl ? (S[31] ^ (m_tx && m_cinv))', 'fl ? (S[30] ^ (m_tx && m_cinv))'),
    ('edit_while_releasing', 'lane', 'ss_lane.v', 'fl ? (S[31] ^ (m_tx && m_cinv)) :', 'fl ? (S[31] ^ e_bit ^ (m_tx && m_cinv)) :'),
    ('clear_forgets_s', 'lane', 'ss_lane.v', '        S <= 0; flushing <= 0; paid <= 0; pe <= 0;', '        flushing <= 0; paid <= 0; pe <= 0;'),
    ('lock_one_clock_late', 'lane', 'ss_lane.v', 'wire cfg_ok     = cfg_static && !busy;', 'wire cfg_ok     = cfg_static && !active && !sy_v;'),
    # the promise: whole, changed only where asked, valid exactly if it was valid, or an alarm
    ('early_payment_silent', 'lane', 'ss_lane.v', 'wire raise  = !m_tx && (unpaid || early || cut);', 'wire raise  = !m_tx && (unpaid || cut);'),
    ('second_payment_silent', 'lane', 'ss_lane.v', 'wire early  = pop_cov && paid && !flushing;', 'wire early  = pop_cov && paid && !flushing && !fl_start;'),
    ('abort_silent', 'lane', 'ss_lane.v', 'wire cut    = (abort && (active || sy_v)) ||', 'wire cut    = (abort && sy_v) ||'),
    ('overflow_silent', 'lane', 'ss_lane.v', '|| starve || (sy_v && full);       //', '|| starve;       //'),
    ('unpaid_silent', 'lane', 'ss_lane.v', "wire unpaid = frame_done && (S != 32'd0);", "wire unpaid = frame_done && (S[31:1] != 31'd0);"),
    ('edit_wrong_bit', 'lane', 'ss_lane.v', "wire        e_bit = e_hit && eh[{2'b01, eoff[2:0]}]", "wire        e_bit = e_hit && eh[{2'b01, ~eoff[2:0]}]"),
    ('edit_one_bit_longer', 'lane', 'ss_lane.v', "wire        e_last = pop_cov && e_hit && (eoff[2:0] == 3'd7);", "wire        e_last = pop_cov && e_hit && (eoff == 14'd8);"),
    ('alarm_not_passed_on', 'lane', 'ss_lane.v', "alarm_o <= 1'b0; else alarm_o <= raise;", "alarm_o <= 1'b0; else alarm_o <= raise && !cmd;"),
    # what leaves the edit stage is what the pin shows, and parity follows the edits
    ('level_before_edit', 'lane', 'ss_lane.v', 'if (m_async) ov <= ob;', 'if (m_async) ov <= b;'),
    ('second_half_wrong', 'lane', 'ss_lane.v', 'else if (!ph2) begin ov <= hb;', 'else if (!ph2) begin ov <= !ov;'),
    ('parity_not_repaired', 'lane', 'ss_lane.v', 'pe <= pe ^ flip;', 'pe <= pe | flip;'),
    # the queues of the lane
    ('fifo_overrun', 'lane', 'ss_lane.v', 'wire       push = sy_v && !full && !clr;', 'wire       push = sy_v && !clr;'),
    ('fifo_wrap', 'lane', 'ss_lane.v', "rp <= (rp == DEPTH - 6'd1) ? 6'd0", "rp <= (rp == DEPTH - 6'd2) ? 6'd0"),
    ('byte_queue_both', 'lane', 'ss_lane.v', "if (tbn == 2'd1) tb0 <= lput_d;", "if (tbn == 2'd0) tb0 <= lput_d;"),
    ('byte_queue_value', 'lane', 'ss_lane.v', 'else tb1 <= lput_d; tbn', 'else tb1 <= ~lput_d; tbn'),
    # edits never change the timing
    ('edit_stalls_output', 'timing', 'ss_lane.v', "assign pop = !clr && (fill != 6'd0) &&", "assign pop = !clr && (fill != 6'd0) && !(e_drop) &&"),
    ('edit_ends_frame', 'timing', 'ss_lane.v', '&& !sy_v && (fc >= fin)', '&& !sy_v && (fc >= fin) && !eh_v'),
    # threads and pins
    ('write_wrong_thread', 'core', 'ss_core.v', 'else if (we) rf[{t, wa}] <= wd;', "else if (we) rf[{t ^ {1'b0, &wa}, wa}] <= wd;"),
    ('flag_leak', 'core', 'ss_core.v', 'if (op_alu) begin fz[t] <=', 'if (op_alu) begin fz[xi[1:0]] <='),
    ('mask_ignored', 'core', 'ss_core.v', "a_ob[k] != A_NONE && mk16[16*k + {28'd0, a_pb[k]}]", 'a_ob[k] != A_NONE'),
    ('mask_of_another_thread', 'core', 'ss_core.v', "a_ob[k] != A_NONE && mk16[16*k + {28'd0, a_pb[k]}]", "a_ob[k] != A_NONE && (mk16[16*k + {28'd0, a_pb[k]}] || (fire[k ^ 1] && mk16[16*(k ^ 1) + {28'd0, a_pb[k]}]))"),
    ('foreign_lane_config', 'core', 'ss_core.v', "cidx[5:4] == 2'd2 && own1;", "cidx[5:4] == 2'd2;"),
    ('lane_mask_ignored', 'core', 'ss_core.v', 'if (l_adrv[0] && lm0[l_ap0])', 'if (l_adrv[0])'),
    ('lane_order', 'core', 'ss_core.v', 'if (l_drv[0]  && lm0[l_op0]) begin', 'if (l_drv[0]  && lm0[l_op0] && !l_drv[1]) begin'),
    ('drain_mask_ignored', 'core', 'ss_core.v', 'od <= (od & ~mk8) | (cfg_v[7:0] & mk8);', 'od <= cfg_v[7:0];'),
    ('drain_drives_high', 'core', 'ss_core.v', "fe <= pe[13:0] & ~{6'd0, od & pv[7:0]};", 'fe <= pe[13:0];'),
    # the host port
    ('write_while_all_run', 'host', 'ss_host.v', "else if (&run) refused <= 1'b1;", "else if (1'b0) refused <= 1'b1;"),
    ('lost_push_not_told', 'host', 'ss_host.v', "push <= 0; if (qfull[push_t]) refused <= 1'b1;", 'push <= 0;'),
    ('alarm_lost_when_cleared', 'host', 'ss_host.v', "if (lane_alarm[1]) alarm[1] <= 1'b1;", "if (lane_alarm[1] && !(up && n == 5'd15)) alarm[1] <= 1'b1;"),
    ('alarm_cleared_with_irq', 'host', 'ss_host.v', 'alarm <= alarm & ~sn[14:13]; end', 'alarm <= alarm & ~sn[14:13] & ~{2{sn[4]}}; end'),
    ('write_address_moves', 'host', 'ss_host.v', 'im_addr = rad[9:1];', 'im_addr = ad[9:1];'),
]


def run(job):
    name, task, edit, solver = job
    mode, depth, files, script = TASKS[task]
    d = f'{WORK}/{name}'
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    for path in files:
        text, base = open(f'{HERE}/../{path}', encoding='utf8').read(), os.path.basename(path)
        if edit and edit[0] == base:
            if text.count(edit[1]) != 1:
                return name, task, f'PATCH DOES NOT APPLY ({text.count(edit[1])} matches)', 0
            text = text.replace(edit[1], edit[2])
        open(f'{d}/{base}', 'w', encoding='utf8').write(text)
    names = '\n'.join(map(os.path.basename, files))
    open(d + '/t.sby', 'w').write(f'[options]\nmode {mode}\ndepth {depth}\n[engines]\nsmtbmc {solver}\n[script]\n{script}\n[files]\n{names}\n')
    t = time.time()
    try:
        out = subprocess.run(['sby', '-f', 't.sby'], cwd=d, capture_output=True, text=True, timeout=int(os.environ.get('LIMIT', 300))).stdout
    except subprocess.TimeoutExpired:
        return name, task, 'TIMEOUT', time.time() - t
    done = re.search(r'DONE \((\w+)', out)
    why = sorted(set(re.findall(r'Assert failed in \w+: (?:\w+\.)?(\w+)', out))) or [x[-120:] for x in out.split('\n') if 'ERROR' in x or 'Unreached' in x][:3]
    return name, task, (done[1] if done else 'ERROR') + (' breaks: ' + ', '.join(why) if why else ''), time.time() - t


def main():
    want = sys.argv[1] if len(sys.argv) > 1 else ''
    jobs = [(f'prove_{t}_{s}', t, None, s) for t in TASKS for s in SOLVERS] + [(f'bug_{n}', t, (f, a, b), SOLVERS[0]) for n, t, f, a, b in BUGS]
    bad = 0
    with ThreadPoolExecutor(min(12, os.cpu_count())) as ex:
        for name, task, result, dt in ex.map(run, [j for j in jobs if want in j[0] or want == j[1]]):
            # a planted bug must break a property, not merely fail to compile
            good = result.startswith('PASS') if name.startswith('prove') else result.startswith(('FAIL', 'UNKNOWN')) and 'breaks: ' in result and 'ERROR' not in result
            bad += not good
            print(f'{"ok  " if good else "BAD "} {name:32} {task:7} {dt:5.1f}s  {result}', flush=True)
    sys.exit(bad != 0)


if __name__ == '__main__':
    main()
