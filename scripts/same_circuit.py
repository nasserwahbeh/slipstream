#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Turn the RTL and the final netlist into two circuits without registers, so that ABC can prove them equal. same_circuit.sh calls it:
  same_circuit.py RTL.json GATES.json RTL.blif GATES.blif [fault]

Every register is cut open: what it holds becomes an input of the circuit, and its next value, reset and clock become outputs. The two
memories are cut out in the same way. If all outputs are equal for all inputs, and paired registers start with the same value, then both
chips do the same in every clock for ever, whatever happens at the pins. Registers are paired by name, or by their neighbours where layout
took the name. A wrong pair can only make the comparison fail. With a fault number, one gate of the netlist is changed first."""
import json
import random
import sys

GATE = {'$_NOT_': 'A 0', '$_BUF_': 'A 1', '$_AND_': 'AB 11', '$_OR_': 'AB 1- -1', '$_XOR_': 'AB 10 01', '$_MUX_': 'ABS 1-0 -11'}
REGISTER = {f'$_DFF_{clock}{reset}{value}_': (clock == 'N', reset == 'N', int(value)) for clock in 'PN' for reset in 'PN' for value in '01'}
STATE = 'host.st'                    # 0 to 2 in the RTL. The gates have a register for each state; those for 2 and 1 are called [1] and [2]
BELOW_48 = [f'core.lane{i}.{p}' for i in '01' for p in ('rp', 'wp')]                    # positions in a queue with 48 places


class Circuit:
    def __init__(self, file, fault=None):
        modules = json.load(open(file, encoding='utf8'))['modules'].values()
        top = next(m for m in modules if int(m.get('attributes', {}).get('top', '0'), 2))
        self.ports, self.cells = top['ports'], {n: c for n, c in top['cells'].items() if c['type'] != '$scopeinfo'}
        if fault:
            cell = random.Random(int(fault)).choice([c for c in self.cells.values() if c['type'] in ('$_AND_', '$_OR_', '$_XOR_')])
            cell['type'] = '$_OR_' if cell['type'] == '$_AND_' else '$_AND_'
        self.names = {name: net['bits'][0] for name, net in top['netnames'].items() if len(net['bits']) == 1}
        self.registers = {c['connections']['Q'][0]: c for c in self.cells.values() if c['type'] in REGISTER}
        self.driver = {c['connections']['Y'][0]: c for c in self.cells.values() if c['type'] in GATE}
        self.pins = {bit: f'pin:{name}[{i}]' for name, p in self.ports.items() for i, bit in enumerate(p['bits']) if p['direction'] == 'input'}
        self.lines, self.inputs, self.outputs = [], [], []

    def next(self, register): return self.registers[register]['connections']['D'][0]
    def first(self, register): return REGISTER[self.registers[register]['type']][2]                 # its value after reset

    def origin(self, bit):
        """Where a wire comes from, through inverters and buffers."""
        while bit in self.driver and self.driver[bit]['type'] in ('$_NOT_', '$_BUF_'):
            bit = self.driver[bit]['connections']['A'][0]
        return bit

    def sources(self, bit):
        """All registers and pins that a wire depends on."""
        seen, todo = set(), [bit]
        while todo:
            bit = todo.pop()
            if bit not in seen:
                seen.add(bit)
                if bit in self.driver:
                    todo += [b[0] for p, b in self.driver[bit]['connections'].items() if p != 'Y']
        return seen & (self.registers.keys() | self.pins.keys())

    def neighbours(self, paired):
        """For each register that is not in paired {register: name}: the names of those it influences and of those it depends on."""
        found = {r: {('from', paired.get(s) or self.pins.get(s)) for s in self.sources(self.next(r))} for r in self.registers if r not in paired}
        for p, name in paired.items():
            for r in self.sources(self.next(p)) & found.keys():
                found[r].add(('to', name))
        return found

    # ---- writing
    def node(self, bit): return f'n{bit}' if isinstance(bit, int) else 'one' if bit == '1' else 'zero'              # an x counts as 0
    def table(self, inputs, output, *rows): self.lines.append(f'.names {" ".join([*inputs, output])}\n' + ''.join(f'{r} 1\n' for r in rows))

    def input(self, name, bit, inverted=False):
        self.inputs.append(name)
        self.table([name], self.node(bit), '0' if inverted else '1')

    def output(self, name, bit, inverted=False):
        self.outputs.append(name)
        self.table([self.node(bit)], name, '0' if inverted else '1')

    def clocked(self, name, register):
        falling, low, _ = REGISTER[self.registers[register]['type']]
        self.output(f'reset:{name}', self.registers[register]['connections']['R'][0], low)
        self.output(f'clock:{name}', self.registers[register]['connections']['C'][0], falling)

    def rest(self):
        """Pins, memories and gates."""
        for name, port in self.ports.items():
            for i, bit in enumerate(port['bits']):
                (self.input if port['direction'] == 'input' else self.output)(f'pin:{name}[{i}]', bit)
        for name, c in self.cells.items():
            if c['type'].startswith('RM_IHPSG13'):
                for port, bits in c['connections'].items():
                    for i, bit in enumerate(bits):
                        (self.input if port == 'A_DOUT' else self.output)(f'memory:{name}.{port}[{i}]', bit)
            elif c['type'] in GATE:
                ports, *rows = GATE[c['type']].split()
                self.table([self.node(c['connections'][p][0]) for p in ports], self.node(c['connections']['Y'][0]), *rows)
            elif c['type'] not in REGISTER:
                sys.exit(f'what is a {c["type"]}?')

    def write(self, file):
        names = [line.split('\n')[0].split()[1:] for line in self.lines]
        driven, used = [n[-1] for n in names], {n for each in names for n in each[:-1]}
        if len(set(driven)) != len(driven) or used - {*driven, *self.inputs, 'zero', 'one'}:
            sys.exit(f'{file}: a wire has two drivers or none')
        with open(file, 'w', encoding='utf8') as f:
            f.write(f'.model chip\n.inputs {" ".join(sorted(self.inputs))}\n.outputs {" ".join(sorted(self.outputs))}\n')
            f.write('.names zero\n.names one\n1\n' + ''.join(self.lines) + '.end\n')


def pair(rtl, gates):
    """Returns [(name, register in the RTL, register in the gates)]."""
    mine, theirs, pairs = {}, {}, []

    def add(name, r, g):
        mine[r] = theirs[g] = name
        pairs.append((name, r, g))

    for name in sorted(gates.names.keys() & rtl.names.keys()):
        r, g = rtl.origin(rtl.names[name]), gates.origin(gates.names[name])
        if r in rtl.registers and g in gates.registers and r not in mine and g not in theirs and not name.startswith(STATE):
            add(name, r, g)
    left_rtl, left_gates = rtl.neighbours(mine), gates.neighbours(theirs)
    alike = sorted(((len(a & b) / len(a | b), r, g) for r, a in left_rtl.items() for g, b in left_gates.items()), reverse=True)
    for likeness, r, g in alike:
        name = min(n for n, bit in rtl.names.items() if bit == r)
        if likeness > .5 and r not in mine and g not in theirs and not name.startswith(STATE):
            add(name, r, g)
    return pairs


def main(rtl_json, gates_json, rtl_blif, gates_blif, fault=None):
    rtl, gates = Circuit(rtl_json), Circuit(gates_json, fault)
    pairs = pair(rtl, gates)
    inverted = 0
    for name, r, g in pairs:
        flip = rtl.first(r) != gates.first(g)               # all gates start with 0: one that must start with 1 sits between two inverters
        inverted += flip
        for circuit, bit, f in ((rtl, r, False), (gates, g, flip)):
            if name[:-3] in BELOW_48 and name[-3:] == '[4]':
                circuit.inputs.append(f'held:{name}')
                circuit.table([f'held:{name}', f'held:{name[:-3]}[5]'], circuit.node(bit), '10')               # 48 and more never come in ...
            else:
                circuit.input(f'held:{name}', bit, f)
            circuit.output(f'next:{name}', circuit.next(bit), f)
            circuit.clocked(name, bit)

    for name in BELOW_48:
        rtl.outputs.append(f'over:{name}')
        rtl.table([rtl.node(rtl.next(rtl.names[f'{name}[{i}]'])) for i in (4, 5)], f'over:{name}', '11')             # ... or come next
        gates.output(f'over:{name}', '0')

    # The state: two free inputs give all values but 3, which must never come next
    low, high = (rtl.names[f'{STATE}[{i}]'] for i in (0, 1))
    left = gates.registers.keys() - {g for _, _, g in pairs}
    two, one = (gates.names[f'{STATE}[{i}]'] for i in (1, 2))
    zero, = left - {one, two}
    if [rtl.first(b) for b in (low, high)] + [gates.first(b) for b in (zero, one, two)] != [0] * 5:
        sys.exit('the state does not start with 0')
    for circuit in (rtl, gates):
        circuit.inputs += ['state:a', 'state:b']
    rtl.table(['state:a', 'state:b'], rtl.node(low), '10')
    rtl.table(['state:b'], rtl.node(high), '1')
    after = [rtl.node(rtl.next(b)) for b in (low, high)]
    for value, row in enumerate(('00', '10', '01')):
        rtl.outputs.append(f'state:next {value}'.replace(' ', '='))
        rtl.table(after, rtl.outputs[-1], row)
    rtl.outputs.append('state:3')
    rtl.table(after, 'state:3', '11')
    gates.table(['state:a', 'state:b'], gates.node(zero), '1-', '-1')                  # state 0, stored inverted, because it is the first
    gates.table(['state:a', 'state:b'], gates.node(one), '10')
    gates.table(['state:b'], gates.node(two), '1')
    for value, bit in enumerate((zero, one, two)):
        gates.output(f'state:next={value}', gates.next(bit), value == 0)
        gates.clocked(f'state={value}', bit)
        rtl.clocked(f'state={value}', low)
    gates.output('state:3', '0')

    # Registers that synthesis left out are always equal to another one, or keep their first value for ever. In the comparison they are
    # replaced by that, and one more output shows whether their next value still agrees
    twins, constants = [], []
    for bit in rtl.registers.keys() - {r for _, r, _ in pairs} - {low, high}:
        name, value = min(n for n, b in rtl.names.items() if b == bit), rtl.first(bit)
        needs = rtl.sources(rtl.next(bit))
        twin = next((p for p in pairs if rtl.first(p[1]) == value and rtl.sources(rtl.next(p[1])) ^ needs <= {bit, p[1]}), None) if needs - {bit} else None
        if twin:
            twins.append(f'{name} = {twin[0]}')
            rtl.table([f'held:{twin[0]}'], rtl.node(bit), '1')
            rtl.table([rtl.node(rtl.next(bit)), rtl.node(rtl.next(twin[1]))], f'differs:{name}', '01', '10')
        else:
            constants.append(name)
            rtl.table([], rtl.node(bit), *([''] if value else []))
            rtl.table([rtl.node(rtl.next(bit))], f'differs:{name}', '0' if value else '1')
        rtl.outputs.append(f'differs:{name}')
        gates.output(f'differs:{name}', '0')

    rtl.rest()
    gates.rest()
    if sorted(rtl.inputs) != sorted(gates.inputs) or sorted(rtl.outputs) != sorted(gates.outputs):
        sys.exit(f'pins or memories do not match: {sorted({*rtl.inputs, *rtl.outputs} ^ {*gates.inputs, *gates.outputs})[:9]}')
    rtl.write(rtl_blif)
    gates.write(gates_blif)
    print(f'{len(pairs)} registers paired, {inverted} of them stored inverted. {STATE} is 2 in the RTL and 3 in the gates.\n'
          f'Left out by synthesis: {", ".join(twins)}, constant {", ".join(constants)}. {len(rtl.inputs)} inputs, {len(rtl.outputs)} outputs to compare')


main(*sys.argv[1:])
