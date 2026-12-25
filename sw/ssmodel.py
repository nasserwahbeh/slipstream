# SPDX-License-Identifier: Apache-2.0
"""Cycle-accurate reference model of the Slipstream core, written from docs/SPEC.md.
Lanes are not modelled here: they are checked against independent frame decoders and by proof."""
from dataclasses import dataclass

M16 = 0xFFFF


@dataclass
class Host:
    """What the host port asks of the core in one clock. im, dm: (write, address, data). push: (thread, word)."""
    start: int = 0
    stop: int = 0
    irqclr: int = 0
    pop: int = 0
    im: tuple = None
    dm: tuple = None
    push: tuple = None


class Thread:
    def __init__(s, n):
        s.n, s.run, s.pc, s.r = n, 0, 0, [0] * 8
        s.reset()

    def reset(s):
        s.Z = s.C = s.lc = s.wc = s.ld = 0
        s.late = s.ovr = s.ill = 0
        s.per = s.frac = s.phase = s.evt = 0
        s.tp = s.ep = s.np = 0
        s.arm = None              # dict of the armed action
        s.inp = None              # (reg, msb, bit)


class Core:
    def __init__(s, prog, mask=(0x3FFF,) * 4, entry=(0, 0, 0, 0), run=0xF, lown=0):
        s.im = list(prog) + [0] * (512 - len(prog))
        s.dm = [0] * 1024
        s.th = [Thread(i) for i in range(4)]
        s.cnt, s.acc, s.etime = [0] * 4, [0] * 4, [0] * 4
        s.mask, s.lown = mask, lown
        s.s1 = s.s2 = s.s3 = 0
        s.now = s.ph = 0
        s.v = s.e = s.od = 0      # pin registers
        s.fv = s.fe = 0           # final register
        s.q = [[] for _ in range(4)]
        s.oq, s.irq = [], 0
        s.entry, s.startmask = entry, run
        s.slots = {}              # thread -> fetched instruction waiting to execute
        s.imq = s.dmq = None      # last word each memory put out
        s.used = set()            # shared parts the executing thread uses in this clock
        s.ack = (0, 0, 0)         # host requests served: program memory, data memory, push

    def start(s, m):
        for t in s.th:
            if m >> t.n & 1 and not t.run:
                t.reset(); t.run, t.pc = 1, s.entry[t.n]
                s.slots.pop(t.n, None)

    def clock(s, pins, host=Host()):
        """One clock: compute from current state, then commit."""
        th, s2, s3, now = s.th, s.s2, s.s3, s.now
        full, waiting = [len(q) == 4 for q in s.q], len(s.oq)
        s.used.clear()
        # events
        tick, ee, ne = [0] * 4, [0] * 4, [0] * 4
        for i, t in enumerate(th):
            tick[i] = int(t.per != 0 and s.cnt[i] == 0)
            p = t.evt & 15
            a, b = s2 >> p & 1, s3 >> p & 1
            rise, fall = int(a and not b), int(b and not a)
            ee[i], ne[i] = (fall, rise) if t.evt >> 4 & 1 else (rise, fall)
        fire = [False] * 4
        for i, t in enumerate(th):
            if t.arm:
                k = t.arm['sync']
                fire[i] = bool((True, tick[i] or t.tp, ee[i] or t.ep, ne[i] or t.np)[k])
        # pins (lowest thread number wins)
        nv, ne_ = s.v, s.e
        for i in (3, 2, 1, 0):
            if fire[i]:
                for p, a in th[i].arm['acts']:
                    if a and s.mask[i] >> p & 1:
                        bit = 1 << p
                        if a == 1: nv &= ~bit
                        elif a == 2: nv |= bit
                        elif a == 3: nv = (nv & ~bit) | (~s.v & bit)
                        ne_ = ne_ & ~bit if a == 7 else ne_ | bit
        # slot of thread ph
        t = th[s.ph]; i = s.ph
        fx = dict(iss=None, pload=[False] * 4, clr=False, evtw=False, cfg=None, rvdone=False, od=s.od)
        newinp = [None] * 4
        for j, u in enumerate(th):
            if fire[j] and u.arm['in'] is not None:
                r, msb, pin = u.arm['in']
                newinp[j] = (r, msb, s2 >> pin & 1)
        if t.run and i in s.slots:
            s._exec(t, s.slots[i], fire[i], fx, now, s2)
        # commit thread time bases
        for j, u in enumerate(th):
            k = u.arm['sync'] if fire[j] else 0
            pl = fx['pload'][j] or (fire[j] and u.arm['p'])
            auto = u.evt >> 5 & 1 and (ee[j] or (u.evt >> 6 & 1 and ne[j]))
            if pl or auto:
                s.cnt[j], s.acc[j] = max(u.phase, 1) - 1, 0
            elif tick[j]:
                x = s.acc[j] + u.frac
                s.cnt[j], s.acc[j] = (u.per - 1 + (x >> 8)) & M16, x & 255
            elif u.per:
                s.cnt[j] = (s.cnt[j] - 1) & M16
            if k == 1 and u.tp: u.late = 1
            if (ee[j] and u.ep and k != 2) or (ne[j] and u.np and k != 3): u.ovr = 1

            def pend(old, ev, used): return int(bool(((old or ev) and not used) or (old and ev)))
            u.tp, u.ep, u.np = pend(u.tp, tick[j], k == 1), pend(u.ep, ee[j], k == 2), pend(u.np, ne[j], k == 3)
            if pl: u.tp = 0
            if ee[j] or ne[j]: s.etime[j] = now
            if fire[j]:
                u.arm = None
        if fx['evtw'] or fx['clr']: t.ep = t.np = 0
        if fx['clr']: t.tp = t.late = t.ovr = t.ill = 0
        if fx['cfg']: setattr(t, *fx['cfg'])
        if fx['rvdone']: t.inp = None
        for j, u in enumerate(th):
            if newinp[j]: u.inp = newinp[j]
        if fx['iss']: t.arm = fx['iss']
        od0, s.od = s.od, fx['od']
        # fetch for the thread that executed last clock
        f = (s.ph - 1) & 3
        s.slots.pop(f, None)
        ia, da, pa = int(bool(host.im) and not th[f].run), int(bool(host.dm) and 'dm' not in s.used), int(bool(host.push) and 'q' not in s.used)
        if th[f].run: s.slots[f] = s.imq = s.im[th[f].pc]
        s.fv, s.fe = s.v & ~od0, s.e & ~(od0 & s.v)
        s.v, s.e = nv, ne_
        s.s3, s.s2, s.s1 = s.s2, s.s1, pins
        s.now = (now + 1) & M16
        s.ph = (s.ph + 1) & 3
        # host: a memory or queue is served only while no thread uses it
        if ia:
            write, a, d = host.im
            if write: s.im[a] = d
            else: s.imq = s.im[a]
        if da:
            write, a, d = host.dm
            if write: s.dm[a] = d
            else: s.dmq = s.dm[a]
        if pa and not full[host.push[0]]: s.q[host.push[0]].append(host.push[1])
        if host.pop and waiting: s.oq.pop(0)
        if host.irqclr and 'irq' not in s.used: s.irq = 0
        for u in th:
            if host.stop >> u.n & 1: u.run, u.arm = 0, None
        s.ack = (ia, da, pa)
        s.start(host.start)

    def _exec(s, t, w, firing, fx, now, s2):
        op = w >> 28
        R = t.r
        f = lambda hi, lo: w >> lo & ((1 << (hi - lo + 1)) - 1)
        imm = w & M16
        acts = [(f(25, 22), f(21, 19)), (f(18, 15), f(14, 12))]
        outs = any(a in (4, 5) for _, a in acts)
        sh, msb = f(7, 7), f(8, 8)
        if t.arm:
            if t.arm['in'] is not None: return
            late_ops = op in (0, 1, 13, 14, 15) or (op == 4 and f(27, 24) in (5, 6))
            if not firing and late_ops: return
        if t.inp:
            r, m, b = t.inp
            R[r] = ((R[r] << 1) & M16 | b) if m else (R[r] >> 1 | b << 15)
            t.C = b
            fx['rvdone'] = True
            if not (op == 0 and not (outs and sh)): return
        nxt = (t.pc + 1) & 511
        if op == 0:
            r = f(11, 9)
            d = R[r] >> 15 if msb else R[r] & 1
            res = []
            inp = None
            for p, a in acts:
                if a == 6:
                    if inp is None: inp = (r, msb, p)
                    a = 0
                elif a == 4: a = 1 + d
                elif a == 5: a = 2 - d
                res.append((p, a))
            if outs:
                t.C = d
                if sh: R[r] = (R[r] << 1) & M16 if msb else R[r] >> 1
            if f(5, 5):
                t.lc = (t.lc - 1) & 255
                if t.lc: nxt = (t.pc - f(4, 2)) & 511
            fx['iss'] = {'sync': f(27, 26), 'p': f(6, 6), 'acts': res, 'in': inp}
        elif op == 1:
            if s2 >> f(25, 22) & 1 == f(21, 21): t.Z, t.wc = 0, 0
            elif f(20, 20) and t.wc == imm: t.Z, t.wc = 1, 0
            else:
                t.wc = (t.wc + 1) & M16
                return
        elif op == 3:
            rd, fn = f(27, 25), f(21, 18)
            a, b = R[rd], imm if f(17, 17) else R[f(24, 22)]
            write = fn not in (8, 13)
            if fn == 0: y = b
            elif fn in (1, 14):
                x = a + b + (t.C if fn == 14 else 0); y, t.C = x & M16, x >> 16
            elif fn in (2, 8): y = (a - b) & M16; t.C = int(a >= b)
            elif fn in (3, 13): y = a & b
            elif fn == 4: y = a | b
            elif fn == 5: y = a ^ b
            elif fn == 6: y = a << (b & 15) & M16
            elif fn == 7: y = a >> (b & 15)
            elif fn == 9: y = (a << 1 & M16) ^ (b if (a >> 15) ^ t.C else 0)
            elif fn == 10: y, t.C = (a << 1 & M16) | t.C, a >> 15
            elif fn == 11: y, t.C = a >> 1 | t.C << 15, a & 1
            elif fn == 12: y = (b << 8 | b >> 8) & M16
            else: y = int(f'{b:016b}'[::-1], 2)
            t.Z = int(y == 0)
            if write: R[rd] = y
        elif op == 4:
            c = f(27, 24)
            if c == 7: t.lc = (t.lc - 1) & 255
            pin = s2 >> f(19, 16) & 1
            lane = False          # no lane owned in the model
            if (True, t.Z, not t.Z, t.C, not t.C, pin, not pin, t.lc != 0, len(s.q[t.n]) > 0, len(s.oq) < 8,
                lane, lane, lane, lane, lane, lane)[c]:
                nxt = f(8, 0)
        elif op == 5: R[f(27, 25)] = nxt; nxt = f(8, 0)
        elif op == 6: nxt = R[f(24, 22)] & 511
        elif op == 7:
            ad = (R[f(24, 22)] + imm) & 1023
            if not t.ld:
                t.ld, t.ldv = 1, s.dm[ad]
                s.dmq = t.ldv
                s.used.add('dm')
                return
            t.ld = 0; R[f(27, 25)] = t.ldv
        elif op == 8:
            s.dm[(R[f(24, 22)] + imm) & 1023] = R[f(27, 25)]
            s.used.add('dm')
        elif op == 9:
            d = f(21, 19)
            q, n = (s.oq, 8) if d & 4 else (s.q[d], 4)
            if len(q) >= n: return
            if not d & 4: s.used.add('q')
            q.append((t.n, R[f(24, 22)]) if d & 4 else R[f(24, 22)])
        elif op == 10:
            if not s.q[t.n]: return
            R[f(27, 25)] = s.q[t.n].pop(0)
        elif op == 11: pass
        elif op == 12: R[f(27, 25)] = 0x8000
        elif op == 13:
            ix, v = f(27, 22), imm if f(17, 17) else R[f(21, 19)]
            if ix == 0: fx['cfg'] = ('per', v); fx['pload'][t.n] = True
            elif ix == 1: fx['cfg'] = ('frac', v & 255)
            elif ix == 2: fx['cfg'] = ('phase', v)
            elif ix == 3: fx['cfg'] = ('evt', v & 127); fx['evtw'] = True
            elif ix == 4:
                m = s.mask[t.n] & 255
                fx['od'] = s.od & ~m | v & m
        elif op == 14:
            ix = f(24, 19)
            R[f(27, 25)] = {0: now, 1: t.late | t.ovr << 1 | t.ill << 2, 2: s.etime[t.n], 3: s2, 4: t.n}.get(ix, 0)
        elif op == 15:
            sub = f(27, 24)
            if sub == 1: t.run = 0; return
            if sub == 2: fx['pload'][t.n] = True
            elif sub == 3:
                s.irq = 1
                s.used.add('irq')
            elif sub == 4: t.lc = (imm if f(17, 17) else R[f(21, 19)]) & 255
            elif sub == 5: fx['clr'] = True
        else:
            t.ill, t.run = 1, 0
            return
        t.pc = nxt
