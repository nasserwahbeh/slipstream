// SPDX-License-Identifier: Apache-2.0
// The chip, made from src/*.v by Verilator, and what surrounds it on a board: clock, reset, pull-ups, wires between pins,
// signals from outside and a host at the SPI port. chip.js calls the functions marked API.
#include <pthread.h>
#include <sched.h>

#include <cstdint>
#include <memory>
#include <vector>

#include "Vtt_um_nwahbeh_slipstream.h"
#include "verilated.h"

#define API extern "C" __attribute__((used, visibility("default")))
// A device model written in JavaScript. It gets the clock number, uio[0..7] and from bit 8 on uo[0..7], and returns the uio pins that
// it pulls low.
extern "C" __attribute__((import_module("env"), import_name("device"))) uint32_t js_device(double clock, uint32_t pins);

// Verilator's runtime asks these questions about processors; a web page has no answer.
extern "C" int pthread_getaffinity_np(pthread_t, size_t, cpu_set_t *) { return -1; }
extern "C" int pthread_setaffinity_np(pthread_t, size_t, const cpu_set_t *) { return -1; }
extern "C" int sched_getcpu() { return 0; }

namespace {
constexpr int INPUTS = 13;                      // uio[0..7], then ui[3..7]
constexpr size_t TRACE_MAX = 2 * 1500000;       // two words per change
struct Edge { double t; int input, level; };    // t in clocks

std::unique_ptr<VerilatedContext> context;
std::unique_ptr<Vtt_um_nwahbeh_slipstream> chip;
uint64_t n;                                     // clocks since the reset
uint8_t host;                                   // ui[2:0] = CS_n, MOSI, SCK
uint32_t driven, level;                         // one bit per input: what comes from outside
uint8_t pull;                                   // uio pins with a pull-up; the others have a pull-down
int wire[INPUTS];                               // output pin that is wired to this input, or -1
bool device, recording, logging;
uint32_t pins;
std::vector<Edge> edges;
size_t edge;
std::vector<uint32_t> trace;                    // clock, pins, clock, pins ... for every change
std::vector<uint32_t> steps;                    // inputs, outputs, inputs, outputs ... for every evaluation, to repeat in another simulator
uint8_t io[4096];

void settle() {
  chip->eval();
  if (!logging) return;
  steps.push_back(chip->clk | chip->rst_n << 1 | chip->ui_in << 8 | chip->uio_in << 16);
  steps.push_back(chip->uo_out | chip->uio_out << 8 | uint32_t(chip->uio_oe) << 16);
}

// Changes until time t. True if there were any.
bool signals(double t) {
  bool any = false;
  for (; edge < edges.size() && edges[edge].t <= t; edge++, any = true) {
    uint32_t bit = 1u << edges[edge].input;
    driven = edges[edge].level < 0 ? driven & ~bit : driven | bit;
    level = edges[edge].level > 0 ? level | bit : level & ~bit;
  }
  return any;
}

uint8_t pads() {                                // the uio pads: a 0 from anybody wins, and if nobody drives, the resistor does
  uint8_t out = chip->uio_out | ~chip->uio_oe, in = level | ~driven;
  return out & in & (chip->uio_oe | driven | pull);
}

void inputs() {
  chip->ui_in = (level & driven) >> 8 << 3 | host;
  chip->uio_in = pads();
}

// One clock. Rising edge at n - 1/2, falling edge at n. Signals from outside may move before either, because the lanes sample on both.
void tick() {
  chip->clk = 1;
  settle();
  if (signals(n - .5)) { inputs(); settle(); }
  chip->clk = 0;
  settle();
  uint32_t out = pads() | chip->uo_out << 8;
  signals(n);
  if (device) {
    uint32_t low = js_device(double(n), out) & 0xFF;
    driven = (driven & ~0xFFu) | low;
    level &= ~0xFFu;
  }
  for (int i = 0; i < INPUTS; i++)
    if (wire[i] >= 0) {
      driven |= 1u << i;
      level = (level & ~(1u << i)) | (out >> (wire[i] < 8 ? wire[i] : wire[i] + 2) & 1) << i;
    }
  inputs();
  // uio[0..7], uo[1..7] (uo[0] belongs to the SPI port), ui[3..7], uio_oe
  uint32_t now = pads() | (chip->uo_out & 0xFE) << 8 | uint32_t(chip->ui_in >> 3) << 16 | uint32_t(chip->uio_oe) << 21;
  if (recording && (now != pins || trace.empty()) && trace.size() < TRACE_MAX) { trace.push_back(uint32_t(n)); trace.push_back(now); }
  pins = now;
  n++;
}
}  // namespace

// Power up with random contents in the memories and in every register that reset does not reach, as in a real chip.
API void power_up(int seed) {
  chip.reset();
  context = std::make_unique<VerilatedContext>();
  context->randReset(2);
  context->randSeed(seed);
  chip = std::make_unique<Vtt_um_nwahbeh_slipstream>(context.get());
  n = 0; host = 4; driven = level = 0; pull = 0xFF; device = recording = false; pins = 0; edge = 0;
  edges.clear(); trace.clear();
  for (int &w : wire) w = -1;
  chip->clk = 0; chip->ena = 1; chip->rst_n = 1; chip->ui_in = host; chip->uio_in = 0xFF; settle();
  chip->rst_n = 0; settle();
  steps.clear();                                // until now the outputs were random here and unknown in other simulators
  for (int i = 0; i < 5; i++) tick();
  chip->rst_n = 1;
  for (int i = 0; i < 5; i++) tick();
}

API const char *verilog() { return VERILOG; }    // SHA-256 of the files it was made from, given by build.sh
API void run(int clocks) { while (clocks-- > 0) tick(); }
API double clocks() { return double(n); }
API uint32_t pin_levels() { return pins; }
API void set_device(int on) { device = on; }
API void set_pull(int ups) { pull = ups; }
API void set_wire(int input, int output) { wire[input] = output; }
API void add_edge(double t, int input, int lv) { edges.push_back({t, input, lv}); }       // times must not go back

// One SPI transfer in mode 0: chip select low, the bytes in io[] out, the answer into io[].
API uint8_t *spi_buffer() { return io; }
API void spi(int bytes, int half) {
  host &= ~4; run(half);
  for (int i = 0; i < bytes; i++) {
    int in = 0;
    for (int b = 7; b >= 0; b--) {
      host = (host & 4) | (io[i] >> b & 1) << 1; run(half);
      in = in << 1 | (chip->uo_out & 1);
      host |= 1; run(half);
      host &= ~1;
    }
    io[i] = in;
  }
  run(half); host |= 4; run(2 * half);
}

API void record(int on) { recording = on; if (on) trace.clear(); }
API uint32_t *trace_data() { return trace.data(); }
API int trace_size() { return int(trace.size()); }
API int trace_full() { return trace.size() >= TRACE_MAX; }

// Everything the chip got and gave, evaluation by evaluation. Switch it on before power_up().
API void log_steps(int on) { logging = on; }
API uint32_t *step_data() { return steps.data(); }
API int step_count() { return int(steps.size()); }
