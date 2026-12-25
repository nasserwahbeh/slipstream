// SPDX-License-Identifier: Apache-2.0
// sw/ssasm.py in JavaScript, line for line, so that a program can be assembled in the page. test.mjs compares the two:
// the same words, the same entry points and the same refusals.

const map = (o) => new Map(Object.entries(o));
const ALU = { mov: 0, add: 1, sub: 2, and: 3, or: 4, xor: 5, shl: 6, shr: 7, cmp: 8, crc: 9, rcl: 10, rcr: 11, swap: 12, tst: 13, adc: 14, rev: 15 };
const JMP = { jmp: 0, jz: 1, jnz: 2, jc: 3, jnc: 4, djnz: 7, jq: 8, joq: 9, jrx0: 10, jrx1: 11, jact0: 12, jact1: 13, jtx0: 14, jtx1: 15, jge: 3, jlt: 4 };
const MISC = { nop: 0, halt: 1, trst: 2, irq: 3, lc: 4, clr: 5 };
const LREG = 'mode pins per pfrac gap sof lag polyl polyh width epos edat fpos cmd'.split(' ');
const LGET = 'stat ipos opos rl rh sl sh'.split(' ');
const LIMIT = map({ frac: 255, pfrac: 255, evt: 127, od: 255, lag: 47, width: 32, pins: 0x3FFF, fpos: 0x3FFF, cmd: 15 });   // SPEC sections 4 and 5
const CFG = map({ period: 0, frac: 1, phase: 2, evt: 3, od: 4 }), GET = map({ now: 0, flags: 1, etime: 2, pins: 3, tid: 4 });
for (const n of [0, 1]) {
  LREG.forEach((k, v) => CFG.set(`l${n}.${k}`, 16 * (n + 1) + v));
  LGET.forEach((k, v) => GET.set(`l${n}.${k}`, 16 * (n + 1) + v));
}
const OUT = new Map(), IN = new Map();
for (let i = 0; i < 8; i++) { OUT.set(`uio${i}`, i); IN.set(`uio${i}`, i); }
for (let i = 2; i < 8; i++) OUT.set(`uo${i}`, i + 6);
for (let i = 3; i < 8; i++) IN.set(`ui${i}`, i + 5);
const LEVELS = map({ 0: 1, 1: 2, '~': 3, z: 7 }), QUEUE = map({ t0: 0, t1: 1, t2: 2, t3: 3, host: 4 });
const ILL = 0x20000000;                  // fills unused words: a thread that runs off its end stops and sets ILL

export class AsmError extends Error {}
class BadOperand extends Error {}        // where Python raises ValueError, KeyError or IndexError
const refuse = (text) => { throw new AsmError(text); };

// Regular expressions with Python's idea of \s and \w
const SPACE = '\\t-\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000';
const re = (s, flags = '') => new RegExp(s.replaceAll('\\s', `[${SPACE}]`).replaceAll('\\S', `[^${SPACE}]`).replaceAll('\\w', '[\\p{L}\\p{N}_]'), `u${flags}`);
const ENDS = re('^\\s+|\\s+$', 'g'), LABEL = re('^([A-Za-z_]\\w*):\\s*'), WORDS = re('^(\\S+)(?:\\s+(\\S+)(?:\\s+(.+))?)?$', 's');
const INSTRUCTION = re('^(\\w+)(?:\\.([ten]))?\\s*(.*)$', 's'), LOOP = re('^\\S+\\s+(.+)$', 's'), MEMORY = re('^\\[\\s*(r[0-7])\\s*(?:\\+\\s*(.+))?\\]$', 's');
const strip = (s) => s.replace(ENDS, '');

// ---- expressions: Python's integers, names and operators
const NUMBER = '0[xX](?:_?[\\da-fA-F])+|0[oO](?:_?[0-7])+|0[bB](?:_?[01])+|[1-9](?:_?\\d)*|0(?:_?0)*';
const TOKEN = new RegExp(`[ \\t]*(?:(${NUMBER})(?![\\p{XIDC}.])|([\\p{XIDS}_]\\p{XIDC}*)|(<<|>>|//|[-+*%&|^~()]))`, 'uy');
const LEVEL = { '|': 1, '^': 2, '&': 3, '<<': 4, '>>': 4, '+': 5, '-': 5, '*': 6, '//': 6, '%': 6 };
const KEYWORDS = new Set(('None and as assert async await break class continue def del elif else except finally for from global if import in is '
  + 'lambda nonlocal not or pass raise return try while with yield').split(' '));      // Python reads these as something else than a name

function evaluate(text, names) {
  const unreadable = () => refuse(`cannot parse "${text}"`);
  const source = strip(text.split('#')[0]), tokens = [];
  for (TOKEN.lastIndex = 0; TOKEN.lastIndex < source.length;) {
    const m = TOKEN.exec(source);
    if (!m) unreadable();
    if (KEYWORDS.has(m[2])) unreadable();
    tokens.push({ number: m[1], name: m[2]?.normalize('NFKC'), sign: m[3] });
  }
  // First the whole text becomes functions, then they run: what cannot be read is reported before a name that is not known.
  let i = 0;
  const unary = () => {
    const t = tokens[i++] ?? unreadable();
    if (t.number) { const v = BigInt(t.number.replaceAll('_', '')); return () => v; }
    if (t.name === 'True' || t.name === 'False') return () => BigInt(t.name === 'True');
    if (t.name) return () => names.get(t.name) ?? refuse(`unknown name "${t.name}"`);
    if (t.sign === '-') { const v = unary(); return () => -v(); }
    if (t.sign === '~') { const v = unary(); return () => ~v(); }
    if (t.sign !== '(') unreadable();
    const v = binary(1);
    if (tokens[i++]?.sign !== ')') unreadable();
    return v;
  };
  const binary = (level) => {
    if (level > 6) return unary();
    let left = binary(level + 1);
    while (LEVEL[tokens[i]?.sign] === level) {
      const sign = tokens[i++].sign, a = left, b = binary(level + 1);
      left = () => apply(sign, a(), b(), unreadable);
    }
    return left;
  };
  try {
    const value = binary(1);
    if (i < tokens.length) unreadable();
    return value();
  } catch (e) {
    throw e instanceof RangeError ? new AsmError(`cannot parse "${text}"`) : e;          // a number too big for this machine
  }
}

function apply(sign, a, b, unreadable) {
  const divide = () => { if (b === 0n) unreadable(); const q = a / b; return a % b !== 0n && a < 0n !== b < 0n ? q - 1n : q; };   // rounds down
  switch (sign) {
    case '|': return a | b;
    case '^': return a ^ b;
    case '&': return a & b;
    case '+': return a + b;
    case '-': return a - b;
    case '*': return a * b;
    case '//': return divide();
    case '%': return a - b * divide();
  }
  if (b < 0n) unreadable();                                         // nothing can be shifted by a negative number
  return sign === '<<' ? a << b : a >> b;
}

// ---- the program
// Returns {words, entry: {thread: address}, labels: Map, lines: [line of the instruction at each address], pins: Map}
export function assemble(source, defs = {}) {
  const names = new Map(Object.entries(defs).map(([k, v]) => [k, BigInt(v)])), pins = new Map(), labels = new Map(), equs = new Set();
  const lines = [], entry = new Map();
  let pc = 0;
  source.split(/\r\n|[\n\v\f\r\x1c-\x1e\x85\u2028\u2029]/).forEach((raw, at) => {
    let s = strip(raw.split(';')[0]);
    const no = at + 1;
    try {
      for (let m; (m = LABEL.exec(s));) {
        if (labels.has(m[1]) || names.has(m[1])) refuse(`"${m[1]}" defined twice`);
        labels.set(m[1], pc);
        s = s.slice(m[0].length);
      }
      if (!s) return;
      if (s.startsWith('.')) {
        const [, directive, a, b] = WORDS.exec(s);
        if (directive === '.equ') {
          if (a === undefined) throw new BadOperand('.equ needs a name and a value');
          if (equs.has(a) || labels.has(a)) refuse(`"${a}" defined twice`);
          if (b === undefined) throw new BadOperand('.equ needs a name and a value');
          equs.add(a);
          const v = evaluate(b, names);
          if (!names.has(a)) names.set(a, v);                      // values given from outside win
        } else if (directive === '.pin') {
          if (b === undefined) throw new BadOperand('.pin needs a name and a pad');
          if (!IN.has(b) && !OUT.has(b)) refuse(`no pad "${b}"`);
          if ((pins.get(a) ?? b) !== b) refuse(`pin "${a}" is already ${pins.get(a)}: names are shared by all threads in the file`);
          pins.set(a, b);
        } else if (directive === '.thread') {
          if (!/^[-+]?\d+(_\d+)*$/.test(a ?? '')) throw new BadOperand('.thread needs a number');
          const t = Number(a.replaceAll('_', ''));
          if (!(t >= 0 && t < 4) || entry.has(t)) refuse('bad or repeated thread');
          entry.set(t, null);                                      // the next instruction, after any .org
        } else if (directive === '.org') {
          const v = evaluate([a, b].filter((x) => x !== undefined).join(' '), names);
          if (!(v >= 0n && v < 512n)) refuse(`address ${v} is outside 0 to 511`);
          pc = Number(v);
        } else refuse(`unknown directive ${directive}`);
        return;
      }
    } catch (e) {
      throw atLine(no, e, e.message);
    }
    lines.push({ no, pc, s });
    for (const [t, e] of entry) if (e === null) entry.set(t, pc);
    if (++pc > 512) throw atLine(no, null, 'program longer than 512 words');
  });
  const env = new Map(names);
  for (const [k, v] of labels) env.set(k, BigInt(v));
  for (const [name, pad] of pins) if (!env.has(name)) env.set(name, BigInt(IN.get(pad) ?? OUT.get(pad)));
  if ([...entry.values()].includes(null)) refuse('a thread has no instructions');
  if (new Set(lines.map((l) => l.pc)).size !== lines.length) refuse('two instructions share an address');
  const words = new Array(lines.reduce((top, l) => Math.max(top, l.pc + 1), 0)).fill(ILL), where = [];
  for (const { no, pc, s } of lines) {
    try {
      words[pc] = encode(s, pc, env, pins, labels) >>> 0;
      where[pc] = no;
    } catch (e) {
      throw atLine(no, e, e instanceof AsmError ? e.message : `bad operands: ${s}`);
    }
  }
  return { words, entry: entry.size ? Object.fromEntries(entry) : { 0: 0 }, labels, lines: where, pins };
}

function atLine(no, e, text) {
  if (e && !(e instanceof AsmError || e instanceof BadOperand)) return e;
  return Object.assign(new AsmError(`line ${no}: ${text}`), { line: no });
}

// One instruction, the table in SPEC section 4
function encode(s, pc, env, pins, labels) {
  const m = INSTRUCTION.exec(s) ?? refuse('cannot parse');
  const op = m[1].toLowerCase(), sync = m[2], rest = m[3];
  let a = rest ? rest.split(',').map(strip) : [];

  const isreg = (x) => /^r[0-7]$/.test(x);
  const reg = (x) => (isreg(x) ? +x[1] : refuse(`"${x}" is not a register`));
  const imm = (x, bits = 16) => {
    const v = evaluate(x, env), size = 1n << BigInt(bits);
    if (!(v >= -size / 2n && v < size)) refuse(`${v} does not fit in ${bits} bits`);
    return Number(v & (size - 1n));
  };
  const target = (x) => {
    const v = evaluate(x, env);
    if (!(v >= 0n && v < 512n)) refuse(`address ${v} is outside 0 to 511`);
    return Number(v);
  };
  const pad = (x, table, what) => { const p = pins.get(x) ?? x; return table.get(p) ?? refuse(`"${p}" is not an ${what} pin`); };
  const count = (...n) => { if (!n.includes(a.length)) refuse(`${op} takes ${n.join(' or ')} operands`); };
  const among = (table, x) => { if (!table.has(x)) throw new BadOperand(x); return table.get(x); };
  const value = (x, shift, bits) => (isreg(x) ? reg(x) << shift : 1 << 17 | imm(x, bits));                 // a register or a number

  if (sync && op !== 'pin' && op !== 'nop') refuse(`only pin and nop can wait for .${sync}`);
  if (op === 'pin' || (op === 'nop' && (sync || a.length))) {
    let w = { t: 1, e: 2, n: 3 }[sync] << 26, r = null;
    const acts = [];
    for (const x of a) {
      if (x === 'msb') w |= 1 << 8;
      else if (x === 'sh') w |= 1 << 7;
      else if (x === 'phase') w |= 1 << 6;
      else if (x.startsWith('loop')) {
        const t = LOOP.exec(x)?.[1];
        if (t === undefined) throw new BadOperand(x);
        const off = BigInt(pc) - (labels.has(t) ? BigInt(labels.get(t)) : evaluate(t, env));
        if (!(off >= 0n && off <= 7n)) refuse('loop target must be 0 to 7 words back');
        w |= 1 << 5 | Number(off) << 2;
      } else {
        const cut = x.indexOf('=');
        if (cut < 0) throw new BadOperand(x);
        const p = strip(x.slice(0, cut)), v = strip(x.slice(cut + 1));
        let k = LEVELS.get(v);
        if (k === undefined) {
          const q = /^(outn?|in)\((r[0-7])\)$/.exec(v);
          if (!q) {
            const level = evaluate(v, env);                        // a level given by an expression
            if (level !== 0n && level !== 1n) refuse(`bad pin action "${v}"`);
            acts.push([pad(p, OUT, 'output'), 1 + Number(level)]);
            continue;
          }
          k = { out: 4, outn: 5, in: 6 }[q[1]];
          if (r !== null && r !== reg(q[2])) refuse('one register per pin instruction');
          r = reg(q[2]);
        }
        acts.push([k === 6 ? pad(p, IN, 'input') : pad(p, OUT, 'output'), k]);
      }
    }
    if (acts.length > 2) refuse('at most two pin actions');
    if (acts.filter(([, k]) => k === 6).length > 1) refuse('at most one input per instruction');
    acts.forEach(([p, k], i) => { w |= (p << 3 | k) << [19, 12][i]; });
    return w | (r ?? 0) << 9;
  }
  if (op === 'wait') {
    count(2, 3);
    return 1 << 28 | pad(a[0], IN, 'input') << 22 | imm(a[1], 1) << 21 | (a.length === 3 ? 1 << 20 | imm(a[2]) : 0);
  }
  if (Object.hasOwn(ALU, op)) {
    if (op === 'rcl' || op === 'rcr') { count(1); a = [a[0], '0']; }
    if ((op === 'swap' || op === 'rev') && a.length === 1) a = [a[0], a[0]];
    count(2);
    const w = 3 << 28 | reg(a[0]) << 25 | ALU[op] << 18;
    if ((op === 'shl' || op === 'shr') && !isreg(a[1])) { const v = evaluate(a[1], env); if (!(v >= 0n && v < 16n)) refuse('shift by 0 to 15 only'); }
    return w | value(a[1], 22);
  }
  if (Object.hasOwn(JMP, op)) { count(1); return 4 << 28 | JMP[op] << 24 | target(a[0]); }
  if (op === 'jhi' || op === 'jlo') { count(2); return 4 << 28 | (op === 'jhi' ? 5 : 6) << 24 | pad(a[0], IN, 'input') << 16 | target(a[1]); }
  if (op === 'jal') { count(2); return 5 << 28 | reg(a[0]) << 25 | target(a[1]); }
  if (op === 'jr') { count(1); return 6 << 28 | reg(a[0]) << 22; }
  if (op === 'ld' || op === 'st') {
    count(2);
    const [memory, r] = op === 'ld' ? [a[1], a[0]] : a;
    const q = MEMORY.exec(memory) ?? refuse('address must look like [r1+4]');
    return (op === 'ld' ? 7 : 8) << 28 | reg(r) << 25 | reg(q[1]) << 22 | imm(q[2] || '0', 10);
  }
  if (op === 'push') { count(2); return 9 << 28 | reg(a[1]) << 22 | among(QUEUE, a[0]) << 19; }
  if (op === 'pop') { count(1); return 10 << 28 | reg(a[0]) << 25; }
  if (op === 'lput') { count(2); return 11 << 28 | reg(a[1]) << 22 | imm(a[0], 1) << 21; }
  if (op === 'lget') { count(2); return 12 << 28 | reg(a[0]) << 25 | imm(a[1], 1) << 21; }
  if (op === 'cfg') {
    count(2);
    const top = LIMIT.get(a[0].split('.').at(-1));
    if (top && !isreg(a[1])) { const v = evaluate(a[1], env); if (!(v >= 0n && v <= BigInt(top))) refuse(`${a[0]} takes 0 to ${top}`); }
    return 13 << 28 | among(CFG, a[0]) << 22 | value(a[1], 19);
  }
  if (op === 'get') { count(2); return 14 << 28 | reg(a[0]) << 25 | among(GET, a[1]) << 19; }
  if (Object.hasOwn(MISC, op)) {
    const w = 15 << 28 | MISC[op] << 24;
    if (op === 'lc') { count(1); return w | value(a[0], 19, 8); }
    count(0);
    return w;
  }
  return refuse(`unknown instruction "${op}"`);
}
