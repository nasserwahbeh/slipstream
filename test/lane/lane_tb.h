// SPDX-License-Identifier: Apache-2.0
// Bench for src/ss_lane.v alone. It drives the ports and knows nothing about the insides of the lane: waveforms are made and
// decoded here, and what should come out is computed from docs/SPEC.md sections 5 and 6. Time is counted in clocks.
#pragma once
#include "Vss_lane.h"
#include "verilated.h"
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <random>
#include <string>
#include <vector>

using std::string;
using std::vector;
typedef vector<int> Bits;
typedef std::mt19937 Rng;
static inline int rnd(Rng &r, int a, int b) { return a + (int)(r() % (unsigned)(b - a + 1)); }
static inline double rndf(Rng &r, double a, double b) { return a + (b - a) * (r() / 4294967296.0); }
static inline bool coin(Rng &r) { return r() & 1; }

enum { MODE, PINS, PER, PFRAC, GAP, SOF, LAG, POLYL, POLYH, WIDTH, EPOS, EDAT, FPOS, CMD };
enum { STAT, IPOS, OPOS, RL, RH, SL, SH };
enum { S_ACTIVE = 1, S_LATE = 2, S_OVERFLOW = 4, S_DIRTY = 8, S_LOCKED = 16, S_UNDERRUN = 32, S_EARLY = 64 };
enum {
  M_EN = 1, M_ASYNC = 2, M_RETIME = 4, M_TAIL = 8, M_TX = 16, M_TAP = 32, M_DRV = 64,
  M_IINV = 128, M_OINV = 256, M_PAR = 512, M_ONES = 0x4000, M_CINV = 0x8000
};

struct Tb {
  VerilatedContext ctx;
  Vss_lane v{&ctx};
  long n = 0;                                  // clocks since the last clear()
  long alarms = 0;                             // clocks with the alarm raised since somebody asked, see rang()
  vector<std::pair<double, int>> wave;         // edges on the input pin
  size_t wi = 0;
  int level = 1, pin = 8, get_off = 0, got = 0;
  vector<uint8_t> out, aux;                    // the output pin and the auxiliary pin, one entry per clock
  vector<int> tap;                             // entries taken from the tap queue
  bool we = false, lput = false;
  int off = 0, data = 0, byte = 0;

  Tb() {
    v.clk = 0; v.rst_n = 0; v.eval();
    run(4);
    v.rst_n = 1; v.eval();
    step();
  }
  void step() {
    while (wi < wave.size() && wave[wi].first <= n - 0.5) level = wave[wi++].second;
    int half = level;                          // the pin half a clock earlier
    while (wi < wave.size() && wave[wi].first <= n) level = wave[wi++].second;
    v.pins = level << pin; v.pinsn = half << pin;
    v.cfg_we = we; v.cfg_off = off; v.cfg_d = data; v.lput = lput; v.lput_d = byte; v.get_off = get_off; v.lget = 0;
    v.eval();
    if (n % 4 == 0 && v.lget_vld) { tap.push_back(v.lget_d); v.lget = 1; v.eval(); }
    out.push_back(v.oval); aux.push_back(v.aval); got = v.get_d;
    v.clk = 1; v.eval();
    alarms += v.alarm_o;
    v.clk = 0; v.eval();
    we = lput = false; n++;
  }
  void run(long k) { while (k-- > 0) step(); }
  void until(double t) { while (n < t) step(); }
  void cfg(int o, int d) { we = true; off = o; data = d; step(); run(3); }         // a thread has one slot every 4 clocks
  int get(int o) { get_off = o; step(); return got; }
  bool put(int b) {                                                                // LPUT waits while the buffer is full
    for (long i = 0; i < 200000; i += 4) {
      v.lput = 0; v.eval();
      if (v.lput_rdy) { lput = true; byte = b; step(); run(3); return true; }
      run(4);
    }
    return false;
  }
  bool idle(long limit) { while (v.active_o && limit-- > 0) step(); return !v.active_o; }
  bool rang() { bool r = alarms; alarms = 0; return r; }
  void clear() { out.clear(); aux.clear(); tap.clear(); wave.clear(); wi = 0; n = 0; }
};

struct Conf {
  int mode = 0, per = 6, pfrac = 0, gap = 0, sof = 0, lag = 0, width = 0;
  uint32_t poly = 0;
  int databits() const { return mode >> 10 & 15; }
  bool parity() const { return mode & M_PAR; }
  bool in_inv() const { return mode & M_IINV; }
  bool out_inv() const { return mode & M_OINV; }
  double period() const { return per + pfrac / 256.0; }
  int symbols() const { return databits() + 2 + parity(); }                        // in one asynchronous character
};
static void load(Tb &t, const Conf &c) {
  t.cfg(MODE, 0);
  t.cfg(PINS, 8 | 8 << 4 | 9 << 8 | 2 << 12);                                       // in ui3, out uo2, uo3 high while a frame is sent
  t.cfg(PER, c.per); t.cfg(PFRAC, c.pfrac); t.cfg(GAP, c.gap); t.cfg(SOF, c.sof); t.cfg(LAG, c.lag);
  t.cfg(POLYL, c.poly & 0xFFFF); t.cfg(POLYH, c.poly >> 16); t.cfg(WIDTH, c.width); t.cfg(MODE, c.mode);
}

// ------------------------------------------------------------------------------------------------------------- senders
static double manchester(Tb &t, const Bits &b, double at, double period, double jitter, Rng &r, int inv = 0) {
  int now = 1;
  for (int x : b)
    for (int half = 0; half < 2; half++) {
      int l = half ? x : !x;
      if (l != now) { t.wave.push_back({at + rndf(r, -jitter, jitter), l ^ inv}); now = l; }
      at += period / 2;
    }
  if (!now) t.wave.push_back({at + rndf(r, -jitter, jitter), 1 ^ inv});
  return at;
}
struct Char {
  int data, parity;
  double gap;                                  // idle bit times before it
  double low = 0;                              // a break: the stop bit is low, and the line stays low this many bit times longer
};
static double uart(Tb &t, const vector<Char> &chars, double at, double period, const Conf &c) {
  int now = 1;
  auto put = [&](int l, double bits) {
    if (l != now) { t.wave.push_back({at, l ^ c.in_inv()}); now = l; }
    at += bits * period;
  };
  for (auto &x : chars) {
    put(1, x.gap);
    put(0, 1);
    for (int i = 0; i < c.databits(); i++) put(x.data >> i & 1, 1);
    if (c.parity()) put(x.parity, 1);
    if (x.low) put(0, 1 + x.low);
    put(1, 1);
  }
  return at;
}

// --------------------------------------------------------------------- what must come out: section 6 of the specification
struct Edit {
  int pos, val, mask;
  bool flip;                                   // XOR with val instead of replacing by val
  int queued = 0;                              // output position when it reached the queue, 0 = before the frame
};
static uint32_t crc(uint32_t s, int bit, uint32_t poly) { return (s << 1) ^ (((s >> 31) ^ bit) & 1 ? poly : 0); }
static uint32_t ones(int w) { return w ? ~(uint32_t)((1ull << (32 - w)) - 1) : 0; }                       // the top w bits
struct Expected {
  Bits out, err;
  uint32_t owed = 0;                           // the correction left at the end of the frame
  bool late = false, early = false;            // an edit came too late, the correction was paid before the end
  bool alarm() const { return owed || early; }
};
static Expected expected(const Bits &in, const vector<Edit> &edits, int fpos, const Conf &c) {
  Expected r;
  size_t q = 0;
  bool begun = false, released = false;
  int paying = 0, n = in.size();
  for (int p = 0; p < n; p++) {
    while (q < edits.size() && !begun && edits[q].queued <= p && edits[q].pos < p) { r.late = true; q++; }
    bool hit = q < edits.size() && edits[q].queued <= p && (begun || edits[q].pos == p);
    int k = hit ? p - edits[q].pos : 0, e = 0;
    if (hit && (edits[q].mask >> k & 1)) e = (edits[q].val >> k & 1) ^ (edits[q].flip ? 0 : in[p]);
    if (!paying && released) r.early = true;
    if (!paying && c.width && (p == fpos || ((c.mode & M_TAIL) && n - p == c.width))) { paying = c.width; released = true; }
    if (paying) { e = r.owed >> 31; r.owed <<= 1; paying--; }                      // edits do nothing during the release
    else r.owed = crc(r.owed, e, c.poly);
    r.out.push_back(in[p] ^ e);
    r.err.push_back(e);
    if (hit) { begun = k != 7; q += k == 7; }
  }
  if (q < edits.size()) r.late = true;                                              // the frame ended before the edit did
  return r;
}

// The promise: without an alarm a frame is valid exactly if it was, and only named bits and the last WIDTH bits differ.
static bool promise_kept(const Bits &in, const Expected &x, const vector<Edit> &edits, const Conf &c) {
  uint32_t a = 0x12345678, b = a;                                                   // a receiver's checksum before and after the lane
  for (int p = 0, n = in.size(); p < n; p++) {
    bool named = n - p <= c.width;
    for (auto &e : edits) named |= p >= e.pos && p < e.pos + 8 && (e.mask >> (p - e.pos) & 1);
    if (x.err[p] && !named) return false;
    a = crc(a, in[p], c.poly); b = crc(b, x.out[p], c.poly);
  }
  return a == b;
}

// ------------------------------------------------------------------------------------------------------------ receivers
static vector<uint8_t> upright(const vector<uint8_t> &a, bool inv) {
  vector<uint8_t> o(a);
  if (inv) for (auto &x : o) x ^= 1;
  return o;
}
static string text(const char *f, long a = 0, long b = 0, long c = 0) {
  char z[160];
  snprintf(z, sizeof z, f, a, b, c);
  return z;
}

// Every cell must last PER clocks, within tol, with its middle edge exactly half way. en marks where the frame is.
static string read_manchester(const vector<uint8_t> &line, const vector<uint8_t> &en, int per, int tol, Bits &bits) {
  long n = line.size(), s = 0, half = per / 2;
  while (s < n && !en[s]) s++;
  if (s == n) return "wave: no output";
  long e = s;
  while (e < n && en[e]) e++;
  for (;;) {
    int b = !line[s];
    bits.push_back(b);
    long q = s;
    while (q < e && line[q] == !b) q++;
    if (q - s != half) return text("wave: first half of cell %ld lasts %ld clocks, not %ld", bits.size() - 1, q - s, half);
    while (q < e && line[q] == b) q++;
    if (q == e) return "";
    long cell = q - s, y = q;
    while (y < e && line[y]) y++;
    if (!b && y == e && cell >= per && cell <= per + 1) return "";                  // last cell: the line returns high
    if (cell < per - tol) return text("wave: edge %ld clocks into cell %ld", cell, bits.size() - 1);
    if (cell <= per + tol) {
      for (y = q; y < e && line[y] == line[q];) y++;
      if (y == e && line[q]) return "";                                             // the line went idle
      if (y - q < half) return text("wave: glitch of %ld clocks at the end of cell %ld", y - q, bits.size() - 1);
      s = q;
    } else if (cell >= per - tol + half && cell <= per + tol + half) s = q - half;
    else return text("wave: next edge %ld clocks into cell %ld", cell, bits.size() - 1);
  }
}
// Characters as symbol lists (start, data, parity, stop), and for each break how long the line was low.
static void read_uart(const vector<uint8_t> &line, const vector<uint8_t> &en, const Conf &c, vector<Bits> &chars, vector<long> &low) {
  long n = line.size(), s = 0;
  while (s < n && !en[s]) s++;
  long e = s;
  while (e < n && en[e]) e++;
  for (;;) {
    while (s < e && line[s]) s++;
    if (s == e) return;
    Bits x;
    for (int i = 0; i < c.symbols(); i++) {
      long m = s + (long)floor((i + 0.5) * c.period());
      x.push_back(m < e ? line[m] : 1);
    }
    long from = s;
    s += (long)floor((c.symbols() - 0.5) * c.period());
    if (!x.back()) while (s < e && !line[s]) s++;
    low.push_back(x.back() ? 0 : s - from);
    chars.push_back(x);
  }
}
