// SPDX-License-Identifier: Apache-2.0
// Random frames through one lane, compared with a reference written from the specification.
//   lane_fuzz <manchester | async | send | live> <configurations> <seed>
#include "lane_tb.h"

static std::map<string, long> counts;
static long failures = 0;
static void fail(const char *kind, unsigned seed, int it, const Conf &c, const string &what) {
  if (failures++ < 8)
    printf("FAIL %s seed %u configuration %d: mode %04x per %d.%d gap %d sof %04x lag %d width %d poly %08x | %s\n", kind, seed, it, c.mode,
           c.per, c.pfrac, c.gap, c.sof, c.lag, c.width, c.poly, what.c_str());
}
static uint32_t random_poly(Rng &r, int w) { return w ? ((uint32_t)r() & ones(w)) | 1u << (32 - w) : r(); }
static int random_width(Rng &r) {
  static const int common[] = {0, 5, 8, 15, 16, 24, 32, 32};
  return coin(r) ? common[rnd(r, 0, 7)] : rnd(r, 1, 32);
}
static vector<Edit> random_edits(Rng &r, int n) {
  vector<Edit> e;
  for (int k = rnd(r, 0, 4); k > 0; k--) e.push_back({rnd(r, 0, n + 10), rnd(r, 0, 255), rnd(r, 0, 3) ? 255 : rnd(r, 0, 255), coin(r)});
  if (rnd(r, 0, 4)) std::sort(e.begin(), e.end(), [](const Edit &a, const Edit &b) { return a.pos < b.pos; });
  if (!rnd(r, 0, 3)) for (size_t i = 1; i < e.size(); i++) e[i].pos = e[i - 1].pos + 8;       // back to back
  return e;
}
static void arm(Tb &t, const vector<Edit> &edits, int fpos) {
  for (auto &x : edits) { t.cfg(EPOS, x.pos | (x.flip ? 0x8000 : 0)); t.cfg(EDAT, x.mask << 8 | x.val); }
  if (fpos >= 0) t.cfg(FPOS, fpos);
  t.cfg(CMD, 2);                                                                             // clear the sticky flags
}
// Covered bits begin after the start-of-frame pattern. Returns their position.
static size_t covered(const Bits &rx, int sof) {
  if (!(sof >> 8)) return 0;
  for (size_t i = 7; i < rx.size(); i++) {
    int sh = 0;
    for (size_t k = i - 7; k <= i; k++) sh = sh << 1 | rx[k];
    if (!((sh ^ sof) & sof >> 8)) return i + 1;
  }
  return rx.size();
}
// Status, position, checksum and tap, which work the same way for both line codes.
static string side_results(Tb &t, const Conf &c, const Bits &cov, const Expected &x, const vector<Edit> &edits) {
  int st = t.get(STAT), ipos = t.get(IPOS), want = (x.late ? S_LATE : 0) | (x.owed ? S_DIRTY : 0) | (x.early ? S_EARLY : 0);
  bool rang = t.rang();
  uint32_t R = t.get(RL);
  R |= (uint32_t)t.get(RH) << 16;
  uint32_t q = ones(c.width), a = 0x12345678, b = a;
  if ((st & 0x7F) != want) return text("status %02lx, want %02lx", st & 0x7F, want);
  if (rang != x.alarm()) return text("alarm %ld, want %ld", rang, x.alarm());
  if (!rang && !promise_kept(cov, x, edits, c)) return "the promise of section 6 is broken and there was no alarm";
  for (size_t i = 0; i < cov.size(); i++) { q = crc(q, cov[i], c.poly); a = crc(a, cov[i], c.poly); b = crc(b, x.out[i], c.poly); }
  if ((a ^ b) != x.owed) return "the reference breaks the guarantee of section 6 itself";
  if (cov.empty()) return "";
  if (ipos != (int)(cov.size() & 0x3FFF)) return text("ipos %ld, want %ld", ipos, cov.size());
  if (q != R) return text("R %08lx, want %08lx", R, q);
  int w = (c.mode & M_ASYNC) ? c.databits() : 8;
  if (w > 8) return "";
  size_t whole = cov.size() / w;
  if (t.tap.size() != whole + 1) return text("tap: %ld entries, want %ld", t.tap.size(), whole + 1);
  for (size_t i = 0; i < whole; i++) {
    int v = 0;
    for (int j = 0; j < w; j++) v |= cov[i * w + j] << j;
    if (t.tap[i] >> (8 - w) != v) return text("tap: entry %ld is %04lx, want %02lx in the top bits", i, t.tap[i], v);
  }
  return t.tap[whole] >> 15 ? "" : "tap: no end marker";
}
static void count(const Expected &x) {
  if (x.late) counts["  with a late edit"]++;
  if (x.owed) counts["  not paid out: alarm"]++;
  else if (x.early) counts["  paid out before the end: alarm"]++;
  else if (std::count(x.err.begin(), x.err.end(), 1)) counts["  edited and paid out at the end"]++;
}

static void manchester_frames(unsigned seed, int configurations) {
  Rng r(seed);
  Tb t;
  static const int pers[] = {6, 6, 6, 6, 7, 8, 9, 10, 12, 15, 16, 20, 25, 33};
  static const char *names[] = {"follow", "retime", "tail"};
  for (int it = 0; it < configurations; it++) {
    Conf c;
    int kind = rnd(r, 0, 2), pattern = 0xAB;
    c.per = pers[rnd(r, 0, 13)];
    c.width = kind == 2 ? rnd(r, 1, 32) : random_width(r);
    c.poly = random_poly(r, c.width);
    c.mode = M_EN | M_TAP | M_DRV | (coin(r) ? M_IINV : 0) | (coin(r) ? M_OINV : 0) | (kind ? M_RETIME : 0) | (kind == 2 ? M_TAIL : 0);
    c.lag = kind == 2 ? rnd(r, c.width + 4, 44) : kind ? rnd(r, 3, 44) : coin(r) ? 0 : rnd(r, 0, 47);
    if (!rnd(r, 0, 3)) pattern = 128 | rnd(r, 0, 127);                                       // a first bit of 0 may match a bit that never came
    c.sof = 0xFF00 | pattern;
    double period = c.per * (1 + rndf(r, -400e-6, 400e-6)), jitter = rndf(r, 0, 0.45);
    t.wave.clear(); t.wi = 0; t.level = 1 ^ c.in_inv();
    load(t, c);
    for (int f = rnd(r, 1, 3); f > 0; f--) {
      t.clear();
      Bits in, got, want;
      for (int i = 0; i < 28; i++) in.push_back(!(i & 1));
      for (int i = 7; i >= 0; i--) in.push_back(pattern >> i & 1);
      int n = !rnd(r, 0, 19) ? rnd(r, 2000, 6000) : coin(r) ? 8 * rnd(r, 0, 60) : rnd(r, 0, 500);
      for (int i = 0; i < n; i++) in.push_back(coin(r));
      vector<Edit> edits = random_edits(r, n);
      int fpos = (kind != 2 || !rnd(r, 0, 5)) && rnd(r, 0, 4) ? (coin(r) ? std::max(0, n - c.width) : rnd(r, 0, n + 5)) : -1;     // at the end, or anywhere
      arm(t, edits, fpos);
      double end = manchester(t, in, t.n + rndf(r, 5, 20), period, jitter, r, c.in_inv());
      t.until(end + 3);
      if (!t.idle(c.per * 80)) return fail("manchester", seed, it, c, "the frame never ends");
      t.run(8);
      string e = read_manchester(upright(t.out, c.out_inv()), t.aux, c.per, kind ? 0 : 1, got);
      long lost = (long)in.size() - (long)got.size();                                        // preamble bits used up while locking
      if (e.empty() && (lost < 0 || lost > 8)) e = text("%ld bits lost at the start", lost);
      if (e.empty()) {
        Bits rx(in.begin() + lost, in.end());
        size_t from = covered(rx, c.sof), i = 0;
        Bits cov(rx.begin() + from, rx.end());
        Expected x = expected(cov, edits, fpos, c);
        want.assign(rx.begin(), rx.begin() + from);
        want.insert(want.end(), x.out.begin(), x.out.end());
        while (i < want.size() && want[i] == got[i]) i++;
        e = i < want.size() ? text("wrong bit at covered position %ld of %ld", (long)i - (long)from, cov.size()) : side_results(t, c, cov, x, edits);
        count(x);
      }
      if (!e.empty()) { fail("manchester", seed, it, c, e); break; }
      counts[string("Manchester frames, ") + names[kind] + " mode"]++;
      t.run(rnd(r, 0, 9));
    }
    t.cfg(CMD, 8);
  }
}

static void async_frames(unsigned seed, int configurations) {
  Rng r(seed);
  Tb t;
  static const int pers[] = {8, 16, 60, 130};
  for (int it = 0; it < configurations; it++) {
    Conf c;
    bool retime = !rnd(r, 0, 3), single = !rnd(r, 0, 7);                                     // single: with a tiny GAP every character is a frame
    int db = rnd(r, 0, 2) ? 8 : rnd(r, 1, 12);
    c.per = coin(r) ? rnd(r, 6, 40) : pers[rnd(r, 0, 3)];
    c.pfrac = coin(r) ? rnd(r, 0, 255) : 0;
    c.width = random_width(r);
    c.poly = random_poly(r, c.width);
    c.mode = M_EN | M_ASYNC | M_TAP | M_DRV | (coin(r) ? M_IINV : 0) | (coin(r) ? M_OINV : 0) | (coin(r) ? M_PAR : 0) | db << 10 | (retime ? M_RETIME : 0);
    double pause = retime || single ? 0 : rndf(r, 0, 4), gap = 0.7 + pause + rndf(r, 0.6, 2);           // longest pause inside a frame, and the one that ends it
    c.gap = single ? rnd(r, 0, 3) : (int)(gap * c.period()) + 3;
    c.lag = retime ? rnd(r, (int)gap + 4, 44) : rnd(r, 0, 2) ? 0 : c.symbols() * rnd(r, 0, 47 / c.symbols());  // following holds whole characters
    if (db == 8 && !single && !rnd(r, 0, 4)) c.sof = 0xFF00 | rnd(r, 1, 255);
    bool breaks = !retime && !single && !c.lag && coin(r);
    double period = c.period() * (1 + (retime ? rndf(r, -0.0002, 0.0002) : rndf(r, -0.015, 0.015)));
    t.wave.clear(); t.wi = 0; t.level = 1 ^ c.in_inv();
    load(t, c);
    for (int f = rnd(r, 1, 3); f > 0; f--) {
      t.clear();
      vector<Char> chars;
      if (c.sof) {                                                                           // the pattern has the newest bit last
        int p = 0;
        for (int i = 0; i < 8; i++) p |= (c.sof >> (7 - i) & 1) << i;
        chars.push_back({p, __builtin_parity(p), 0});
      }
      for (int i = single ? 1 : rnd(r, 1, 40); i > 0; i--) {
        int d = r() & ((1 << db) - 1);
        double before = chars.empty() ? 0 : rndf(r, 0, pause);
        if (breaks && !rnd(r, 0, 5)) chars.push_back({0, 0, before, rndf(r, 0.6, 25)});
        else chars.push_back({d, __builtin_parity(d) ^ !rnd(r, 0, 7), before});              // some with wrong parity, which must stay wrong
      }
      Bits all;
      for (auto &x : chars) for (int i = 0; i < db; i++) all.push_back(x.data >> i & 1);
      size_t from = covered(all, c.sof);
      Bits cov(all.begin() + from, all.end());
      vector<Edit> edits = random_edits(r, cov.size());
      int n = cov.size(), fpos = rnd(r, 0, 4) ? (coin(r) ? std::max(0, n - c.width) : rnd(r, 0, n + 5)) : -1;
      arm(t, edits, fpos);
      double end = uart(t, chars, t.n + rndf(r, 5, 20), period, c);
      t.until(end + 3);
      if (!t.idle((long)(c.period() * 80 + c.gap))) return fail("async", seed, it, c, "the frame never ends");
      t.run(8);
      vector<Bits> got;
      vector<long> low;
      read_uart(upright(t.out, c.out_inv()), t.aux, c, got, low);
      Expected x = expected(cov, edits, fpos, c);
      string e = got.size() == chars.size() ? "" : text("%ld characters, want %ld", got.size(), chars.size());
      for (size_t i = 0, p = 0; i < chars.size() && e.empty(); i++) {
        Bits want = {0};
        int flips = 0;
        for (int j = 0; j < db; j++, p++) {
          int err = p >= from ? x.err[p - from] : 0;
          want.push_back((chars[i].data >> j & 1) ^ err);
          flips ^= err;
        }
        if (c.parity()) want.push_back(chars[i].parity ^ flips);
        want.push_back(!chars[i].low);
        if (want != got[i]) e = text("character %ld differs", i);
        if (!chars[i].low) continue;
        double lasts = (c.symbols() + chars[i].low) * period - c.per / 2;                    // a break leaves half a bit shorter
        if (fabs(low[i] - lasts) > 3) e = text("break %ld lasts %ld clocks, want %ld", i, low[i], (long)lasts);
        counts["  breaks passed through"]++;
      }
      if (e.empty()) e = side_results(t, c, cov, x, edits);
      count(x);
      if (!e.empty()) { fail("async", seed, it, c, e); break; }
      counts[string("asynchronous frames, ") + (retime ? "retime mode" : c.lag ? "follow mode with characters held back" : "follow mode")]++;
      if (single) counts["  of one character, ended by a GAP of 0 to 3 clocks"]++;
      t.run(rnd(r, 0, 9));
    }
    t.cfg(CMD, 8);
  }
}

static void sent_frames(unsigned seed, int configurations) {
  Rng r(seed);
  Tb t;
  static const int pers[] = {6, 6, 7, 8, 9, 10, 16, 20};
  for (int it = 0; it < configurations; it++) {
    Conf c;
    bool async = coin(r);
    int db = async && !rnd(r, 0, 3) ? rnd(r, 5, 7) : 8;
    c.per = async ? rnd(r, 5, 40) : pers[rnd(r, 0, 7)];
    c.pfrac = async && coin(r) ? rnd(r, 0, 255) : 0;
    c.width = random_width(r);
    c.poly = random_poly(r, c.width);
    c.sof = async ? 0 : 0xFFAB;
    c.lag = async || rnd(r, 0, 3) ? 0 : rnd(r, 0, 10);
    c.mode = M_EN | M_TX | M_DRV | (async ? M_ASYNC | db << 10 | (coin(r) ? M_PAR : 0) : 0);
    c.mode |= (coin(r) ? M_ONES : 0) | (coin(r) ? M_CINV : 0) | (coin(r) ? M_OINV : 0);
    load(t, c);
    for (int f = rnd(r, 1, 3); f > 0; f--) {
      t.clear();
      vector<int> bytes = async ? vector<int>{} : vector<int>{0x55, 0x55, 0xD5};
      size_t from = async ? 0 : 24;
      for (int i = rnd(r, 1, 40); i > 0; i--) bytes.push_back(r() & ((1 << db) - 1));
      bool check = rnd(r, 0, 4), ok = true;
      for (int b : bytes) {
        ok = ok && t.put(b);
        if (async && !rnd(r, 0, 9)) t.run(rnd(r, 0, 300));
      }
      t.cfg(CMD, check ? 1 : 4);
      if (!ok || !t.idle(4000 + (long)(c.period() * 1000))) return fail("send", seed, it, c, "the frame never ends");
      t.run(4);
      Bits want;
      for (int b : bytes) for (int i = 0; i < db; i++) want.push_back(b >> i & 1);
      uint32_t s = (c.mode & M_ONES) ? ones(c.width) : 0;
      for (size_t i = from; i < want.size(); i++) s = crc(s, want[i], c.poly);
      int inv = !!(c.mode & M_CINV);
      if (check) for (int i = 0; i < c.width; i++) want.push_back((s >> (31 - i) & 1) ^ inv);
      if (check && async) while (want.size() % db) want.push_back(inv);                       // the last character is filled up
      int st = t.get(STAT) & 0x7E;
      string e = st || t.rang() ? text("status %02lx, or an alarm", st) : "";
      Bits got;
      if (async) {
        vector<Bits> chars;
        vector<long> low;
        read_uart(upright(t.out, c.out_inv()), t.aux, c, chars, low);
        for (auto &x : chars) {
          int p = 0;
          for (int j = 0; j < db; j++) { got.push_back(x[1 + j]); p ^= x[1 + j]; }
          if (!x.back() || (c.parity() && x[1 + db] != p)) e = "bad parity or stop bit";
        }
      } else e += read_manchester(upright(t.out, c.out_inv()), t.aux, c.per, 0, got);
      if (e.empty() && got != want) e = text("%ld bits, want %ld, or one of them is wrong", got.size(), want.size());
      if (!e.empty()) { fail("send", seed, it, c, e); break; }
      counts[async ? "asynchronous frames, sent by a thread" : "Manchester frames, sent by a thread"]++;
      t.run(rnd(r, 0, 5));
    }
    t.cfg(CMD, 8);
  }
}

// Ethernet frames whose edits are written while they pass, sometimes too late: the clock in which each one arrives decides.
static void live_edits(unsigned seed, int frames) {
  Rng r(seed);
  Tb t;
  for (int f = 0; f < frames; f++) {
    Conf c;
    c.mode = M_EN | M_TAP | M_DRV; c.sof = 0xFFAB; c.width = 32; c.poly = 0x04C11DB7;
    c.lag = rnd(r, 0, 2) ? 0 : rnd(r, 1, 30);
    load(t, c);
    t.clear();
    Bits in, got;
    for (int i = 0; i < 62; i++) in.push_back(!(i & 1));
    in.push_back(1); in.push_back(1);
    for (int i = 8 * rnd(r, 20, 90); i > 0; i--) in.push_back(coin(r));
    int n = in.size() - 64, next = rnd(r, 0, 40), stage = 0;
    double end = manchester(t, in, 10, c.per, 0, r);
    vector<Edit> edits;
    vector<std::pair<Edit, bool>> held;                                                      // what the lane's queue holds now, and whether it has begun
    Edit e{};
    t.get_off = OPOS;
    while (t.n < end + 300) {
      t.step();
      int o = t.got;                                                                         // output position in the clock that just ended
      if (stage == 2) { stage = 0; e.queued = o; edits.push_back(e); held.push_back({e, false}); }
      while (!held.empty()) {
        auto &h = held[0];
        if (h.first.pos == o) h.second = true;
        if (h.second ? o >= h.first.pos + 8 : h.first.pos < o) held.erase(held.begin());
        else break;
      }
      if (stage == 1) {
        if (held.size() < 3 && t.v.active_o) { t.we = true; t.off = EDAT; t.data = e.mask << 8 | e.val; stage = 2; }
      } else if (stage == 0 && t.v.active_o && o >= next && o < n - 40 && edits.size() < 12) {
        e = {std::max(0, o + rnd(r, -3, 40)), rnd(r, 0, 255), rnd(r, 0, 255), coin(r)};
        t.we = true; t.off = EPOS; t.data = e.pos | (e.flip ? 0x8000 : 0);
        stage = 1; next = o + rnd(r, 0, 25);
      }
    }
    string err = read_manchester(t.out, t.aux, c.per, 1, got);
    Expected x = expected(Bits(in.begin() + 64, in.end()), edits, -1, c);
    int st = t.get(STAT) & 0x7F, want = (x.late ? S_LATE : 0) | (x.owed ? S_DIRTY : 0);
    if (err.empty() && Bits(got.end() - n, got.end()) != x.out) err = "a wrong bit";
    if (err.empty() && st != want) err = text("status %02lx, want %02lx", st, want);
    if (t.rang() != x.alarm() && err.empty()) err = "wrong alarm";
    if (!err.empty()) fail("live", seed, f, c, err);
    counts["Ethernet frames, edits written while they pass"]++;
    counts["  edits written that way"] += edits.size();
    count(x);
    t.cfg(CMD, 10);
  }
}

int main(int argc, char **argv) {
  string kind = argc > 1 ? argv[1] : "";
  int n = argc > 2 ? atoi(argv[2]) : 100;
  unsigned seed = argc > 3 ? atoi(argv[3]) : 1;
  if (kind == "manchester") manchester_frames(seed, n);
  else if (kind == "async") async_frames(seed, n);
  else if (kind == "send") sent_frames(seed, n);
  else if (kind == "live") live_edits(seed, n);
  else { puts("lane_fuzz <manchester | async | send | live> <configurations> <seed>"); return 2; }
  printf("%s %s, seed %u\n", failures ? "FAIL" : "PASS", kind.c_str(), seed);
  for (auto &x : counts) printf("  %7ld %s\n", x.second, x.first.c_str());
  return failures != 0;
}
