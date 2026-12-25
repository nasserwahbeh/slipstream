#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Plant random small faults in the RTL and see whether the checks notice.

    test/mutate.py [count] [seed] [file]

Every fault gets a private copy of the repository. The checks run from quick to slow and stop at the first that fails: lint, the
proofs, random programs or frames against a reference, then the pin tests listed for the file. A fault that passes them all has
survived: either a check is missing or the fault changes nothing that can be seen, so each survivor is read by hand."""
import concurrent.futures as cf
import contextlib
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import threading

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
WORK = os.path.expanduser('~/ssmut')
FEW_PROOFS = threading.Semaphore(4)                                         # a solver can take a gigabyte

FAULTS = [  # what is replaced, by what
    (r'(?<![<>=!&|])&&(?!&)', '||'),
    (r'\|\|', '&&'),
    (r'(?<![<>=!])==(?!=)', '!='),
    (r'!=', '=='),
    (r"\+ (\d+'d1)\b", r'- \1'),
    (r"- (\d+'d1)\b", r'+ \1'),
    (r"(\d+'d)(\d+)", lambda m: m[1] + str(int(m[2]) ^ 1)),
    (r"1'b0", "1'b1"),
    (r"1'b1", "1'b0"),
    (r'(?<=[ (])!(?=[a-z])', ''),
    (r'(?<=[ (])~(?=[a-z])', ''),
    (r'>=', '>'),
    (r' \^ ', ' | '),
    (r'(?<=if \()(?=[a-z])', '!'),
    (r'<= (?=[a-z]\w*;)', '<= ~'),
]

PROOFS = {'ss_lane.v': ['lane', 'timing'], 'ss_core.v': ['core'], 'ss_host.v': ['host']}
RANDOM = {'ss_lane.v': 'test/lane/run.sh 150', 'ss_core.v': 'python test/cosim/cosim.py 16 1500 500'}
PIN_TESTS = {
    'ss_lane.v': [
        'test_eth:rewrite', 'test_eth:tail', 'test_eth:port', 'test_eth:stress', 'test_proto:modbus', 'test_more:uart_lane', 'test_more:flags',
        'test_more:gaps', 'test_robust:alarm_misplaced', 'test_robust:edit_behind_the_end', 'test_robust:messages_back_to_back',
        'test_robust:frame_runs_dry', 'test_robust:first_use_of_a_lane', 'test_robust:alarm_frame_given_up',
    ],
    'ss_core.v': [
        'test_proto:uart', 'test_proto:i2c_controller', 'test_proto:spi_target', 'test_eth:rewrite', 'test_eth:port', 'test_more:uart_lane',
        'test_robust:stop_cancels_armed_action',
        'test_robust:lane_and_thread_share_a_pin', 'test_robust:lane_keeps_to_its_mask', 'test_robust:quiet_reset', 'test_robust:push_race',
        'test_robust:lanes_answer_only_their_owner',
    ],
    'ss_host.v': [
        'test_host', 'test_proto:uart', 'test_eth:port', 'test_more:flags', 'test_more:gaps', 'test_robust:program_write_refused',
        'test_robust:push_race', 'test_robust:broken_off_transfers', 'test_robust:short_chip_select_pause', 'test_robust:alarm_misplaced',
        'test_robust:alarm_lane_1', 'test_robust:chip_select_rises_early', 'test_board:driver',
    ],
}  # fmt: skip


def places(file):
    """The source text, and every (start, end, replacement, line number, line) where a fault can be planted."""
    text = open(f'{REPO}/src/{file}', encoding='utf8').read()
    proof = [m.span() for m in re.finditer(r'^`ifdef SS_PROVE.*?^`(?:else|endif)', text, re.M | re.S)]      # not part of the chip
    found = []
    for pattern, new in FAULTS:
        for m in re.finditer(pattern, text):
            start = text.rfind('\n', 0, m.start()) + 1
            line = text[start : text.find('\n', start)]
            if any(a <= m.start() < b for a, b in proof) or '//' in line[: m.start() - start]:
                continue
            if any(word in line for word in ('!rst_n', 'integer', 'localparam', '_unused')):
                continue
            found.append((m.start(), m.end(), m.expand(new) if isinstance(new, str) else new(m), text.count('\n', 0, start) + 1, line.strip()))
    return text, found


def checks(file, copy):
    yield 'lint', 'scripts/lint.sh'
    for task in PROOFS[file]:
        yield 'proof', f'sed -i "s#~/ssformal#{copy}/f#" formal/run.py; python formal/run.py prove_{task}_bitwuzla'
    if file in RANDOM:
        yield 'random', RANDOM[file]
    for test in PIN_TESTS[file]:
        yield test, f'LIMIT=150 test/run.sh {test}'


def passes(name, command, folder):
    with FEW_PROOFS if name == 'proof' else contextlib.nullcontext():
        job = subprocess.Popen(command, shell=True, cwd=folder, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            return job.wait(timeout=300) == 0
        except subprocess.TimeoutExpired:
            os.killpg(job.pid, signal.SIGKILL)                              # with everything it started
            return False


def try_fault(job):
    number, file, text, (start, end, new, line_number, line) = job
    copy = f'{WORK}/{number}'
    shutil.rmtree(copy, ignore_errors=True)
    shutil.copytree(REPO, copy, ignore=shutil.ignore_patterns('build', 'sim_build', 'runs', '.git', 'gds'))
    with open(f'{copy}/src/{file}', 'w', encoding='utf8') as f:
        f.write(text[:start] + new + text[end:])
    caught = next((name for name, command in checks(file, copy) if not passes(name, command, copy)), None)
    shutil.rmtree(copy, ignore_errors=True)
    return f'{file}:{line_number} "{text[start:end]}" -> "{new}"  | {line[:90]}', caught


def main():
    count, seed = (int(x) for x in (sys.argv[1:3] + ['40', '1'][len(sys.argv[1:3]) :]))
    possible = []
    for file in sys.argv[3:] or PIN_TESTS:
        text, found = places(file)
        possible += [(file, text, place) for place in found]
    assert len(possible) > 50, 'found too few places to plant a fault'
    chosen = random.Random(seed).sample(possible, min(count, len(possible)))
    by = {}
    with cf.ThreadPoolExecutor(int(os.environ.get('WORKERS', 12))) as pool:
        for fault, caught in pool.map(try_fault, [(i, *x) for i, x in enumerate(chosen)]):
            print(f'{caught or "SURVIVED":10} {fault}', flush=True)
            by[caught] = by.get(caught, 0) + 1
    print(f'{len(chosen) - by.get(None, 0)}/{len(chosen)} faults caught (from {len(possible)} possible); by {by}')


if __name__ == '__main__':
    main()
