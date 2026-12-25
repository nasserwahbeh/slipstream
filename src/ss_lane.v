// SPDX-License-Identifier: Apache-2.0
// Slipstream lane: source -> symbols -> FIFO -> edit + checksum correction -> wire.
// See docs/SPEC.md sections 5 and 6.
`default_nettype none

module ss_lane (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [15:0] pins,       // synchronised inputs, 13..15 read 0
    input  wire [15:0] pinsn,      // the same pins half a clock earlier
    // thread side (already qualified with ownership)
    input  wire        cfg_we,
    input  wire [3:0]  cfg_off,
    input  wire [15:0] cfg_d,
    input  wire [3:0]  get_off,
    output reg  [15:0] get_d,
    input  wire        lput,
    input  wire [7:0]  lput_d,
    output wire        lput_rdy,
    input  wire        lget,
    output wire [15:0] lget_d,
    output wire        lget_vld,
    output wire        active_o,
    output reg         alarm_o,    // one clock: a frame did not leave as promised, see `raise` below
    // pin side
    output wire        drv,
    output wire [3:0]  opin,
    output wire        oval,
    output wire [3:0]  apin,
    output wire        adrv,
    output wire        aval
`ifdef SS_PROVE_TIMING
    , output wire [399:0] f_t
`endif
);
  localparam [1:0] K_FRM = 2'd0, K_COV = 2'd1, K_PAR = 2'd2, K_CHK = 2'd3;     // symbol kinds: framing, covered, parity, sent checksum
  localparam [3:0] C_MODE = 4'd0, C_PINS = 4'd1, C_PER = 4'd2, C_PFRAC = 4'd3, C_GAP = 4'd4, C_SOF = 4'd5, C_LAG = 4'd6, C_POLYL = 4'd7,
                   C_POLYH = 4'd8, C_WIDTH = 4'd9, C_EPOS = 4'd10, C_EDAT = 4'd11, C_FPOS = 4'd12, C_CMD = 4'd13;
  localparam [5:0] DEPTH = 6'd48;                 // symbols the FIFO holds: a CRC-32 plus the time to notice the end of a frame
  localparam [15:0] LATEST = 16'd12;              // Manchester: a mid-cell edge may come 3 clocks (12 quarters) late, then the bit is decided
  // State by stage, left to right:
  //   source  on: searching or locked, inside a character, or sending. good: good intervals seen while locking. icnt: phase or idle time.
  //           got, gbit: mid-cell edge seen and the level after it. tmr, tfrac, sidx: bit timer and symbol number in a character.
  //           tb0, tb1, tbn, tsh: bytes to send and the shift register. fend, fend_crc: end command given. tx_chk, chk_left: check bits left.
  //   symbol  sy_v, sy_b, sy_k: one symbol, its bit and its kind. end_in: the source has ended.
  //   input   sh8, sof: start-of-frame match. ipos, R: covered bits seen and their checksum. tq*: tap entries for the thread.
  //   FIFO    fm, wp, rp, fill. cfill: how many of the symbols held are covered.
  //   edit    eq*: queued edits, epos_t and exor_t: the next one. est: the edit at the head has begun. opos: covered bits sent.
  //           S: the correction owed. flushing, flcnt: it is being paid out. paid: that has begun. pe: parity must be flipped.
  //   wire    ot, ofrac: time to the next symbol. ov, hb, ph2, hc: level now, level for the second half, half-cell timer. fc: time since the last one.

  // ------------------------------------------------------------------ config
  reg [15:0] mode, per, gap, sofr;
  reg [13:0] pinr;
  reg [7:0]  pfrac;
  reg [5:0]  lag, width;
  reg [31:0] poly;
  reg [13:0] epos_t;
  reg        exor_t;
  reg [13:0] fpos;
  reg        fvalid;
  reg        f_late, f_ovf, f_dirty, f_lock, f_under, f_early;

  wire m_en = mode[0], m_async = mode[1], m_retime = mode[2], m_tail = mode[3];
  wire m_tx = mode[4], m_tap = mode[5], m_drv = mode[6], m_par = mode[9];
  wire [3:0] m_db = mode[13:10];
  wire m_ones = mode[14], m_cinv = mode[15];

  reg  active, sy_v;
  wire cfg_static = cfg_we && (cfg_off <= C_WIDTH);
  reg  src_v;
  wire tx_on;                                       // a byte is queued or being sent
  wire act        = active || tx_on;
  wire busy       = act || sy_v || src_v;        // locked from the clock that produces the first symbol
  wire cfg_ok     = cfg_static && !busy;
  wire cmd        = cfg_we && (cfg_off == C_CMD);
  reg  mode_new;                                    // MODE was written: start afresh
  always @(posedge clk or negedge rst_n) if (!rst_n) mode_new <= 1'b0; else mode_new <= cfg_ok && (cfg_off == C_MODE);
  wire abort      = (cmd && cfg_d[3]) || !m_en || mode_new;
  wire frame_done;
  wire clr        = abort || frame_done;

  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      mode <= 0; pinr <= 0; per <= 0; pfrac <= 0; gap <= 0; sofr <= 0;
      lag <= 0; poly <= 0; width <= 0;
    end else if (cfg_ok) case (cfg_off)
      C_MODE:  mode <= cfg_d;
      C_PINS:  pinr <= cfg_d[13:0];
      C_PER:   per <= cfg_d;
      C_PFRAC: pfrac <= cfg_d[7:0];
      C_GAP:   gap <= cfg_d;
      C_SOF:   sofr <= cfg_d;
      C_LAG:   lag <= cfg_d[5:0];
      C_POLYL: poly[15:0] <= cfg_d;
      C_POLYH: poly[31:16] <= cfg_d;
      C_WIDTH: width <= cfg_d[5:0];
      default: ;
    endcase

  // ones in the top WIDTH bits
  reg [31:0] ones;
  integer i;
  always @* for (i = 0; i < 32; i = i + 1) ones[i] = ({1'b0, i[5:0]} + {1'b0, width}) >= 7'd32;

  // ------------------------------------------------------------- symbol source
  wire x = pins[pinr[3:0]] ^ mode[7];
  reg  xp;
  wire edg = x ^ xp;

  reg        sy_b, end_in;
  reg [1:0]  sy_k;

  reg        on;          // manchester: searching/locked, async: inside a character, tx: frame running
  reg [2:0]  good;
  reg [15:0] icnt;        // manchester: phase in quarter clocks, mid-cell expected at 4*per. async: idle clocks
  reg        got, gbit;   // a mid-cell edge was seen in this cell, and the level after it
  reg [15:0] tmr;         // cell timer (async, tx)
  reg [7:0]  tfrac;
  reg [3:0]  sidx;        // symbol index inside a character or byte
  reg        ended;
  reg        brk;         // async: the last character ended low (a break), so the return to high needs a symbol of its own

  // Manchester clock recovery, phase in quarter clocks. The input is sampled on both clock edges, so an edge is
  // placed to half a clock. An edge from 1/4 cell before to 3 clocks after the expected mid-cell is a mid-cell edge
  // and pulls the phase an eighth of its error. The bit is decided 3 clocks after mid-cell.
  wire        locked = (good == 3'd4);
  wire [15:0] cell4 = {per[13:0], 2'b0};
  wire [15:0] thr = cell4 - per;
  wire [15:0] lim = cell4 + {per[14:0], 1'b0};            // while searching: no edge for 1.5 cells
  wire        xh = pinsn[pinr[3:0]] ^ mode[7];
  wire        firsth = edg && (xh == x);                  // it happened in the first half of the clock
  wire [15:0] ecnt = icnt - {14'b0, firsth, 1'b0};        // phase at the edge
  wire [15:0] e0 = 16'd4 + {14'b0, firsth, 1'b0};         // phase one clock after an edge taken as zero
  wire signed [16:0] perr = $signed({1'b0, ecnt}) - $signed({1'b0, cell4}) + 17'sd4;
  wire signed [16:0] pull = perr >>> 3;
  wire        in_win = (ecnt >= thr) && (ecnt < cell4 + LATEST);
  wire        decide = locked && (icnt >= cell4 + LATEST);
  wire        hit = locked && edg && in_win && !got && !decide;
  wire        tmr0 = (tmr <= 16'd1);
  wire [8:0]  fsum = {1'b0, tfrac} + {1'b0, pfrac};
  wire [15:0] per_n = per + {15'b0, fsum[8]};

  wire [3:0] idx_par  = m_db + 4'd1;
  wire [3:0] idx_stop = m_par ? m_db + 4'd2 : m_db + 4'd1;

  // transmit byte queue, 2 deep
  reg [7:0] tb0, tb1, tsh;
  reg [1:0] tbn;
  reg       fend, fend_crc, tx_chk;
  reg [5:0] chk_left;
  reg       tpar;
  wire      tx_take;
  assign tx_on = m_tx && m_en && (on || tbn != 2'd0);
  assign lput_rdy = (tbn != 2'd2) && !fend;          // after an end command, bytes wait for the next frame

  // start of frame
  reg [7:0] sh8;
  reg       sof;
  wire [7:0] sh8_n = {sh8[6:0], sy_b};
  wire       cov_now = sof || (sofr[15:8] == 8'd0);

  // combinational source decisions
  reg  src_b, src_end;
  reg  [1:0] src_k;       // K_COV for every data bit; those before the start of frame become K_FRM in in_k below
  wire tx_have = (tbn != 2'd0);
  wire tx_bit_end = m_async ? (sidx == idx_stop) : (sidx == 4'd7 || (tx_chk && chk_left == 6'd1));
  wire chk_more = fend && fend_crc && (chk_left != 6'd0);

  // tx: a new byte is loaded when idle or when the current one finishes
  wire tx_tick = m_tx && m_en && on && tmr0;
  wire tx_start = m_tx && m_en && !on && !ended && (tx_have || (active && fend));
  wire tx_next = tx_tick && tx_bit_end;
  wire tx_load_pt = tx_start || tx_next;
  assign tx_take = tx_load_pt && tx_have;
  wire tx_take_chk = tx_load_pt && !tx_have && chk_more;

  always @* begin
    src_v = 1'b0; src_b = x; src_k = K_FRM; src_end = 1'b0;
    if (m_en && !ended) begin
      if (m_tx) begin
        if (tx_tick) begin
          src_v = 1'b1;
          if (m_async) begin
            if (sidx == 4'd0) src_b = 1'b0;
            else if (sidx <= m_db) begin src_b = tsh[0]; src_k = tx_chk ? K_CHK : K_COV; end
            else if (m_par && sidx == idx_par) begin src_b = tpar; src_k = K_PAR; end
            else src_b = 1'b1;
          end else begin
            src_b = tsh[0]; src_k = tx_chk ? K_CHK : K_COV;
          end
        end
        if (tx_load_pt && !tx_have && !chk_more && (fend || (!m_async && tx_next))) src_end = active;
      end else if (!m_async) begin
        src_b = gbit; src_k = K_COV;
        src_v = on && decide && got;
        src_end = on && decide && !got;
      end else begin
        if (on && tmr0) begin
          src_v = !(sidx == 4'd0 && x);
          if (sidx != 4'd0 && sidx <= m_db) src_k = K_COV;
          else if (m_par && sidx == idx_par) src_k = K_PAR;
        end
        if (!on && active && brk && x) src_v = 1'b1;
        if (!on && active && icnt >= gap) src_end = 1'b1;
      end
    end
  end

  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      xp <= 1'b1; brk <= 0; on <= 0; good <= 0; icnt <= 0; got <= 0; gbit <= 0; tmr <= 0; tfrac <= 0; sidx <= 0;
      tb0 <= 0; tb1 <= 0; tbn <= 0; tsh <= 0; fend <= 0; fend_crc <= 0; tx_chk <= 0;
      chk_left <= 0; tpar <= 0;
      sy_v <= 0; sy_b <= 0; sy_k <= 0; end_in <= 0;
    end else begin
      xp <= x;
      sy_v <= src_v && !clr; sy_b <= src_b; sy_k <= src_k; end_in <= src_end && !clr;
      if (m_async || m_tx) begin if (icnt != 16'hFFFF) icnt <= icnt + 16'd1; end
      else if (icnt < 16'hFFF0) icnt <= icnt + 16'd4;

      if (clr || !m_en) begin
        on <= 0; good <= 0; icnt <= 0; sidx <= 0; tfrac <= 0; fend <= 0; tx_chk <= 0; brk <= 0;
        if (abort) tbn <= 0;
      end else if (ended || src_end) begin
        on <= 0; good <= 0; icnt <= 0;
      end else if (m_tx) begin
        if (on) begin
          if (tmr0) begin
            tmr <= per_n; tfrac <= fsum[7:0];
            sidx <= tx_bit_end ? 4'd0 : sidx + 4'd1;
            if (!m_async || (sidx != 4'd0 && sidx <= m_db)) begin
              tsh <= {1'b0, tsh[7:1]};
              tpar <= tpar ^ tsh[0];
              if (tx_chk && chk_left != 6'd0) chk_left <= chk_left - 6'd1;
            end
          end else tmr <= tmr - 16'd1;
        end
        if (tx_load_pt) begin
          tpar <= 1'b0;
          if (tx_take) begin tsh <= tb0; tx_chk <= 1'b0; on <= 1'b1; end
          else if (tx_take_chk && !(tx_chk && chk_left == 6'd1 && tx_next && !m_async)) begin
            tsh <= 8'd0; tx_chk <= 1'b1; on <= 1'b1;
          end else on <= 1'b0;
          if (tx_start) begin tmr <= per; sidx <= 4'd0; end
        end
      end else if (!m_async) begin
        if (!on) begin
          if (edg) begin on <= 1'b1; good <= 3'd0; icnt <= e0; got <= 1'b0; end
        end else if (!locked) begin
          if (edg) begin
            good <= in_win ? good + 3'd1 : 3'd0;
            icnt <= (in_win && good == 3'd3) ? cell4 + e0 : e0;
            got <= in_win && (good == 3'd3); gbit <= x;
          end else if (icnt >= lim) on <= 1'b0;
        end else if (decide) begin
          icnt <= icnt - cell4 + 16'd4; got <= 1'b0;      // no mid-cell edge: src_end ends the frame
        end else if (hit) begin
          got <= 1'b1; gbit <= x; icnt <= icnt + 16'd4 - pull[15:0];
        end
      end else begin
        if (!on) begin
          if (!x && xp) begin
            on <= 1'b1; sidx <= 4'd0; tmr <= {1'b0, per[15:1]}; tfrac <= 8'd0;
          end
          if (!x) icnt <= 16'd0; else brk <= 1'b0;
        end else begin
          icnt <= 16'd0;
          if (tmr0) begin
            tmr <= per_n; tfrac <= fsum[7:0]; sidx <= sidx + 4'd1;
            if ((sidx == 4'd0 && x) || sidx == idx_stop) on <= 1'b0;
            if (sidx == idx_stop) brk <= !x;
          end else tmr <= tmr - 16'd1;
        end
      end

      // byte queue and frame-end commands
      if (!abort) begin
        case ({lput && lput_rdy, tx_take})
          2'b10: begin if (tbn == 2'd0) tb0 <= lput_d; else tb1 <= lput_d; tbn <= tbn + 2'd1; end
          2'b01: begin tb0 <= tb1; tbn <= tbn - 2'd1; end
          2'b11: begin if (tbn == 2'd1) tb0 <= lput_d; else begin tb0 <= tb1; tb1 <= lput_d; end end
          default: ;
        endcase
        if (cmd && (cfg_d[0] || cfg_d[2]) && !clr && m_tx && act) begin
          fend <= 1'b1; fend_crc <= cfg_d[0]; chk_left <= width;
        end
      end
    end

  // ---------------------------------------------------- input side bookkeeping
  wire       in_data = sy_v && (sy_k == K_COV);
  wire [1:0] in_k = (sy_k == K_COV && !cov_now) ? K_FRM : sy_k;
  wire       in_cov = sy_v && (in_k == K_COV);
  reg [13:0] ipos;             // ipos and R keep their final values until the next frame starts
  reg        fresh;
  reg [31:0] R;
  wire [31:0] Rs = fresh ? ones : R;
  reg [7:0]  tap_sh;
  reg [3:0]  tap_n;
  reg [8:0]  tq [0:3];
  reg [1:0]  tq_w, tq_r;
  reg [2:0]  tq_n;
  wire [3:0] tap_len = m_async ? m_db : 4'd8;
  wire       tap_byte = in_cov && (tap_n + 4'd1 == tap_len);
  wire       ends;                                    // the clock that ends the frame, for whatever reason
  reg        tend;                                    // its marker waits for room in the queue
  wire       tap_push = m_tap && (tap_byte || tend);
  wire       tap_ok = tap_push && (tq_n != 3'd4);
  assign lget_vld = (tq_n != 3'd0);
  assign lget_d = {tq[tq_r][8], 7'b0, tq[tq_r][7:0]};
  wire       tap_pop = lget && lget_vld;

  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      sh8 <= 0; sof <= 0; ipos <= 0; R <= 0; fresh <= 1'b1; tap_sh <= 0; tap_n <= 0; tend <= 0;
      tq_w <= 0; tq_r <= 0; tq_n <= 0;
      tq[0] <= 0; tq[1] <= 0; tq[2] <= 0; tq[3] <= 0;
    end else begin
      if (clr) begin
        sh8 <= 0; sof <= 0; tap_n <= 0;
      end else if (in_data) begin
        sh8 <= sh8_n;
        if (((sh8_n ^ sofr[7:0]) & sofr[15:8]) == 8'd0) sof <= 1'b1;
      end
      if (clr) fresh <= 1'b1; else if (in_cov) fresh <= 1'b0;
      if (in_cov) begin
        ipos <= (fresh ? 14'd0 : ipos) + 14'd1;
        R <= {Rs[30:0], 1'b0} ^ ((Rs[31] ^ sy_b) ? poly : 32'd0);
        tap_sh <= {sy_b, tap_sh[7:1]};
        tap_n <= tap_byte ? 4'd0 : tap_n + 4'd1;
      end
      if (tap_ok) begin
        tq[tq_w] <= tend ? {1'b1, 6'b0, f_late, f_ovf} : {1'b0, sy_b, tap_sh[7:1]};
        tq_w <= tq_w + 2'd1;
      end
      if (tap_pop) tq_r <= tq_r + 2'd1;
      tq_n <= tq_n + {2'b0, tap_ok} - {2'b0, tap_pop};
      tend <= m_tap && (ends || (tend && !tap_ok));
      if (abort) begin tq_w <= 0; tq_r <= 0; tq_n <= 0; tend <= 0; end
    end

  // ------------------------------------------------------------- symbol FIFO
  reg [2:0]  fm [0:47];
  reg [5:0]  wp, rp, fill, cfill;                       // cfill: covered symbols held
  wire       full = (fill == DEPTH);
  wire       push = sy_v && !full && !clr;
  wire       pop;
  wire [2:0] fq = fm[rp];
  wire       b = fq[0];
  wire [1:0] k = fq[2:1];
  integer j;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) for (j = 0; j < 48; j = j + 1) fm[j] <= 3'd0;
    else if (push) fm[wp] <= {in_k, sy_b};

  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin wp <= 0; rp <= 0; fill <= 0; cfill <= 0; end
    else if (clr) begin wp <= 0; rp <= 0; fill <= 0; cfill <= 0; end
    else begin
      if (push) wp <= (wp == DEPTH - 6'd1) ? 6'd0 : wp + 6'd1;
      if (pop)  rp <= (rp == DEPTH - 6'd1) ? 6'd0 : rp + 6'd1;
      fill <= fill + {5'b0, push} - {5'b0, pop};
      cfill <= cfill + {5'b0, push && in_k == K_COV} - {5'b0, pop && k == K_COV};
    end

  // -------------------------------------------------------------- output side
  reg        started;
  reg [15:0] ot;
  reg [7:0]  ofrac;
  reg [15:0] fc;               // clocks since the last symbol left
  wire       otick = (ot <= 16'd1);
  wire       over = (fill > lag);
  wire       starve = m_retime && started && otick && (fill == 6'd0) && !ended;
  assign ends = !clr && !ended && (end_in || starve || (sy_v && full));
  assign pop = !clr && (fill != 6'd0) &&
               (m_retime ? (started ? otick : (over || ended)) : (over || (ended && otick)));
  wire [8:0] osum = {1'b0, ofrac} + {1'b0, pfrac};

  // edit queue
  reg [30:0] eq [0:3];         // {pos, xor, mask, value}
  reg [1:0]  eq_w, eq_r;
  reg [2:0]  eq_n;
  reg        est;
  reg [13:0] opos;
  wire [30:0] eh = eq[eq_r];
  wire        eh_v = (eq_n != 3'd0);
  wire [13:0] eh_pos = eh[30:17];
  wire [13:0] eoff = opos - eh_pos;
  wire        e_hit = eh_v && (est || opos == eh_pos);
  wire        e_bit = e_hit && eh[{2'b01, eoff[2:0]}] && (eh[{2'b0, eoff[2:0]}] ^ (!eh[16] && b));
  wire        pop_cov = pop && (k == K_COV || k == K_CHK);
  wire        e_last = pop_cov && e_hit && (eoff[2:0] == 3'd7);
  wire        e_drop = eh_v && !est && (eh_pos < opos);
  wire        e_rm = e_last || e_drop;
  wire        e_add = cfg_we && (cfg_off == C_EDAT);
  wire        e_addok = e_add && (eq_n != 3'd4);

  // correction
  reg [31:0] S;
  reg        flushing, paid;
  reg [5:0]  flcnt;
  reg        pe;
  wire fl_start = (width != 6'd0) && !flushing &&
                  ((k == K_CHK) ||
                   (k == K_COV && !m_tx && fvalid && opos == fpos) ||
                   (k == K_COV && !m_tx && m_tail && ended && cfill == width));
  wire fl = flushing || fl_start;
  wire s_e  = fl ? S[31] : (m_tx ? b : e_bit);
  wire flip = (k == K_PAR) ? pe :
              (k == K_FRM) ? 1'b0 :
              fl ? (S[31] ^ (m_tx && m_cinv)) : (!m_tx && e_bit);
  wire ob = b ^ flip;

  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      S <= 0; flushing <= 0; flcnt <= 0; paid <= 0; pe <= 0; opos <= 0; est <= 0;
      eq_w <= 0; eq_r <= 0; eq_n <= 0; epos_t <= 0; exor_t <= 0; fpos <= 0; fvalid <= 0;
      eq[0] <= 0; eq[1] <= 0; eq[2] <= 0; eq[3] <= 0;
    end else begin
      if (!active) S <= (m_tx && m_ones) ? ones : 32'd0;
      if (cfg_we && cfg_off == C_EPOS) begin epos_t <= cfg_d[13:0]; exor_t <= cfg_d[15]; end
      if (cfg_we && cfg_off == C_FPOS) begin fpos <= cfg_d[13:0]; fvalid <= 1'b1; end
      if (e_addok) begin eq[eq_w] <= {epos_t, exor_t, cfg_d}; eq_w <= eq_w + 2'd1; end
      if (e_rm) begin eq_r <= eq_r + 2'd1; est <= 1'b0; end
      else if (pop_cov && e_hit) est <= 1'b1;
      eq_n <= eq_n + {2'b0, e_addok} - {2'b0, e_rm};
      if (pop_cov) begin
        opos <= opos + 14'd1;
        S <= {S[30:0], 1'b0} ^ ((S[31] ^ s_e) ? poly : 32'd0);
        pe <= pe ^ flip;
        if (fl_start) begin flushing <= (width != 6'd1); flcnt <= width - 6'd1; paid <= 1'b1; end
        else if (flushing) begin flcnt <= flcnt - 6'd1; if (flcnt == 6'd1) flushing <= 1'b0; end
      end else if (pop) pe <= 1'b0;
      if (clr) begin
        S <= 0; flushing <= 0; paid <= 0; pe <= 0; opos <= 0; est <= 0; fvalid <= 0;
        eq_w <= 0; eq_r <= 0; eq_n <= 0;
      end
    end

  // waveform
  reg        ov, hb, ph2, en;
  reg [15:0] hc;
  wire [15:0] half = {1'b0, per[15:1]};
  wire [15:0] fin = m_async ? per : {per[13:0], 2'b0} + per;      // the frame is over 1 bit time after its last symbol, Manchester 5
  assign frame_done = active && ended && (fill == 6'd0) && !sy_v && (fc >= fin);

  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      active <= 0; ended <= 0; started <= 0; ot <= 0; ofrac <= 0; fc <= 0;
      ov <= 1'b1; hb <= 1'b1; ph2 <= 1'b1; hc <= 0; en <= 0;
    end else if (clr) begin
      active <= 0; ended <= 0; started <= 0; ot <= 0; ofrac <= 0; fc <= 0;
      ov <= 1'b1; hb <= 1'b1; ph2 <= 1'b1; hc <= 0; en <= 0;
    end else begin
      if (sy_v) active <= 1'b1;
      if (ends) ended <= 1'b1;
      if (fc != 16'hFFFF) fc <= fc + 16'd1;
      if (!otick) ot <= ot - 16'd1;
      if (pop) begin
        started <= 1'b1; en <= 1'b1; fc <= 16'd1;
        ot <= per + {15'b0, osum[8]}; ofrac <= osum[7:0];
        if (m_async) ov <= ob;
        else begin ov <= ~ob; hb <= ob; ph2 <= 1'b0; hc <= half; end
      end else if (!m_async && started) begin
        if (hc > 16'd1) hc <= hc - 16'd1;
        else if (!ph2) begin ov <= hb; ph2 <= 1'b1; hc <= half + 16'd1 + {15'b0, per[0]}; end
        else ov <= 1'b1;
      end
    end

  // The promise for a frame that is passed on: it leaves whole, differs only in bits that an edit named and in its last WIDTH covered bits,
  // and is valid exactly if it came in valid. Whatever else a program makes of it raises the alarm, which only the host can clear.
  wire unpaid = frame_done && (S != 32'd0);
  wire early  = pop_cov && paid && !flushing;                                  // the correction was paid out and the frame goes on
  wire cut    = (abort && (active || sy_v)) || starve || (sy_v && full);       // something that came in will not leave
  wire raise  = !m_tx && (unpaid || early || cut);
  always @(posedge clk or negedge rst_n) if (!rst_n) alarm_o <= 1'b0; else alarm_o <= raise;

  // sticky flags for the program
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin f_late <= 0; f_ovf <= 0; f_dirty <= 0; f_lock <= 0; f_under <= 0; f_early <= 0; end
    else begin
      if (cmd && cfg_d[1]) begin f_late <= 0; f_ovf <= 0; f_dirty <= 0; f_lock <= 0; f_under <= 0; f_early <= 0; end
      if (e_drop || (frame_done && (eq_n != 3'd0 || e_add))) f_late <= 1'b1;     // came too late, or the frame ended before it
      if ((sy_v && full && !clr) || (m_tap && tap_byte && (tend || !tap_ok)) || (e_add && !e_addok)) f_ovf <= 1'b1;
      if (unpaid && !m_tx) f_dirty <= 1'b1;
      if (early && !m_tx) f_early <= 1'b1;
      if (cfg_static && busy) f_lock <= 1'b1;
      if (starve || (src_end && m_tx && !fend)) f_under <= 1'b1;
    end

  always @* case (get_off)
    4'd0: get_d = {9'b0, f_early, f_under, f_lock, f_dirty, f_ovf, f_late, act};
    4'd1: get_d = {2'b0, ipos};
    4'd2: get_d = {2'b0, opos};
    4'd3: get_d = R[15:0];
    4'd4: get_d = R[31:16];
    4'd5: get_d = S[15:0];
    4'd6: get_d = S[31:16];
    default: get_d = 16'd0;
  endcase

  assign active_o = act;
  assign drv  = m_en && m_drv;
  assign opin = pinr[7:4];
  assign apin = pinr[11:8];
  assign adrv = drv && (pinr[13:12] != 2'd0);
  wire gated = (pinr[13:12] == 2'd1);           // differential pair: both low when idle
  assign oval = (gated ? (ov && en) : ov) ^ mode[8];
  assign aval = gated ? (!ov && en) ^ mode[8] : en;

  wire _unused = &{1'b0, pull[16], sh8[7], tap_sh[0], eoff[13:3]};

`ifdef SS_PROVE_TIMING
  // everything that can influence when something happens; the edit path must not be part of it
  assign f_t = {{(400 - 317){1'b0}}, mode_new, brk, pop, active, ph2, en, mode, pinr, per, pfrac, gap, sofr, lag, poly, width, on, good, icnt, got, gbit, tmr, tfrac,
                sidx, xp, tb0, tb1, tbn, tsh, fend, fend_crc, tx_chk, chk_left, tpar, sy_v, sy_b, sy_k, end_in, sh8, sof, tap_n,
                wp, rp, fill, ended, started, ot, ofrac, fc, hc};
`endif
`ifdef SS_PROVE
  // ---- properties of the real lane, see docs/SPEC.md section 6 and docs/VERIFICATION.md
  reg past = 1'b0; always @(posedge clk) past <= 1'b1;
  always @* if (!past) assume (!rst_n);
  function [31:0] step(input [31:0] s, input d); step = {s[30:0], 1'b0} ^ ((s[31] ^ d) ? poly : 32'd0); endfunction
  // A: a receiver's checksum over what came in. B: the same over what went out. Same arbitrary start value.
  (* anyconst *) reg [31:0] f_init;
  reg [31:0] A, B;
  reg past2 = 1'b0; always @(posedge clk) past2 <= past && rst_n;
  reg [15:0] pmode; always @(posedge clk or negedge rst_n) if (!rst_n) pmode <= 16'd0; else pmode <= mode;
  wire same_mode = (pmode == mode);
  reg touched;                     // an edit was accepted, or a transmission is running
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin A <= f_init; B <= f_init; touched <= 1'b0; end
    else if (clr) begin A <= f_init; B <= f_init; touched <= 1'b0; end
    else begin
      if (pop_cov) begin A <= step(A, b); B <= step(B, ob); end
      if (e_addok) touched <= 1'b1;
    end
  always @* if (rst_n) begin
    if (!m_tx && active) begin
      honest: assert ((A ^ B) == S);                          // the correction is exactly the damage done so far
      if (!touched) clean: assert (S == 32'd0 && !flip);      // no edit: every bit leaves as it came
    end
    if (!active) idle: assert (opos == 14'd0 && !flushing && fill == 6'd0 && !started && !est && !pe);
    if (!active && !sy_v && past2) zero: assert (S == 32'd0 || !same_mode || m_tx);
    if (sy_v && !active && !m_tx) ready: assert (S == 32'd0);
    if (!active) equal: assert (A == f_init && B == f_init);
    bounds: assert (fill <= 6'd48 && wp < 6'd48 && rp < 6'd48 && eq_n <= 3'd4 && tq_n <= 3'd4 && tbn <= 2'd2);
    ring: assert ({1'b0, rp} + {1'b0, fill} == {1'b0, wp} || {1'b0, rp} + {1'b0, fill} == {1'b0, wp} + 7'd48);
    queue: assert (eq_w - eq_r == eq_n[1:0]);
    if (!touched) noedit: assert (eq_n == 3'd0 && !est && (m_tx || !pe));
    if (pop && k == K_FRM) plain: assert (ob == b);         // framing is never touched
  end
  // The whole correction is paid out: for a left-aligned polynomial, S is 0 when the release ends.
  wire [31:0] low = ~ones;
  wire aligned = ((poly & low) == 32'd0) && (width != 6'd0) && (width <= 6'd32);
  reg [31:0] topc; integer fi;
  always @* for (fi = 0; fi < 32; fi = fi + 1) topc[fi] = ({1'b0, fi[5:0]} + {1'b0, flcnt}) >= 7'd32;
  reg was_fl; always @(posedge clk or negedge rst_n) if (!rst_n) was_fl <= 0; else was_fl <= flushing && !clr;
  always @* if (rst_n && aligned && active) begin
    lowbits: assert ((S & low) == 32'd0);
    if (flushing) paying: assert ((S & ~topc) == 32'd0 && flcnt != 6'd0 && flcnt < width);
    if (was_fl && !flushing) settled: assert (S == 32'd0);
  end
  // Symbols leave the FIFO in the order and with the value they entered: follow one arbitrary symbol.
  (* anyseq *) wire pick; reg trk; reg [5:0] tpos; reg [2:0] tval;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) trk <= 1'b0;
    else if (clr) trk <= 1'b0;
    else if (!trk) begin
      if (push && pick) begin trk <= 1'b1; tval <= {in_k, sy_b}; tpos <= fill - {5'b0, pop}; end
    end else if (pop) begin if (tpos == 6'd0) trk <= 1'b0; else tpos <= tpos - 6'd1; end
  wire [6:0] taddr = {1'b0, rp} + {1'b0, tpos};
  wire [5:0] tidx = (taddr >= 7'd48) ? taddr[5:0] - 6'd48 : taddr[5:0];
  always @* if (rst_n && trk) begin
    order: assert (tpos < fill && fm[tidx] == tval);
    if (pop && tpos == 6'd0) same: assert ({k, b} == tval);
  end
  // The promise, see `raise`. P is one arbitrary covered position, and trk above follows one arbitrary symbol.
  (* anyconst *) reg [13:0] P;
  function names(input [30:0] e); reg [13:0] o; begin o = P - e[30:17]; names = (o < 14'd8) && e[{2'b01, o[2:0]}]; end endfunction
  reg named, changed, raised; reg [13:0] from;              // an accepted edit names P, the bit at P left changed, where the release began
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin named <= 1'b0; changed <= 1'b0; raised <= 1'b0; from <= 14'd0; end
    else if (clr) begin named <= 1'b0; changed <= 1'b0; raised <= 1'b0; end
    else begin
      if (e_addok && names({epos_t, exor_t, cfg_d})) named <= 1'b1;
      if (pop_cov && opos == P && ob != b) changed <= 1'b1;
      if (raise) raised <= 1'b1;
      if (pop_cov && fl_start) from <= opos;
    end
  wire [13:0] w14 = {8'd0, width};
  always @* if (rst_n && !m_tx) begin
    if (sy_v && !push) lost: assert (raise);
    if (clr && active && !raised && !raise) begin           // the frame ends, in whatever way, and no alarm was raised
      valid: assert (A == B);
      whole: assert (!trk);
      if (changed && !named) local: assert ((opos - P) != 14'd0 && (opos - P) <= w14);
    end
  end
  // what makes it inductive
  wire [1:0] q1 = eq_r + 2'd1, q2 = eq_r + 2'd2, q3 = eq_r + 2'd3;
  always @* if (rst_n) begin
    queued: assert (named || !((eq_n > 3'd0 && names(eq[eq_r])) || (eq_n > 3'd1 && names(eq[q1])) || (eq_n > 3'd2 && names(eq[q2])) || (eq_n > 3'd3 && names(eq[q3]))));
    if (est) inside: assert (eh_v && eoff >= 14'd1 && eoff <= 14'd7);
    if (!active) fresh_start: assert (!paid && !changed && !raised);
    if (sy_v && sy_k == K_CHK) sent0: assert (m_tx);
    if (trk && tval[2:1] == K_CHK) sent1: assert (m_tx);
    if (flushing) window: assert (active && paid && flcnt != 6'd0 && flcnt < width && (opos - from) == w14 - {8'd0, flcnt});
    if (!m_tx && paid && !raised && !flushing) finished: assert ((opos - from) == w14);
    if (!m_tx && changed && !named && !raised) by_release: assert (paid && (P - from) < (flushing ? w14 - {8'd0, flcnt} : w14));
  end
  // Bytes to send leave their buffer in the order and with the value they entered: follow one arbitrary byte.
  (* anyseq *) wire bpick; reg btrk; reg [1:0] bpos; reg [7:0] bval;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) btrk <= 1'b0;
    else if (abort) btrk <= 1'b0;
    else if (!btrk) begin
      if (lput && lput_rdy && bpick) begin btrk <= 1'b1; bval <= lput_d; bpos <= tbn - {1'b0, tx_take}; end
    end else if (tx_take) begin if (bpos == 2'd0) btrk <= 1'b0; else bpos <= bpos - 2'd1; end
  always @* if (rst_n && btrk)
    border: assert (bpos < tbn && (bpos == 2'd0 ? tb0 : tb1) == bval);
  // The output registers carry exactly the bit that left the edit stage, until the next one leaves. Manchester: its complement first.
  reg l_pop, l_ob, l_async, l_ov, l_hb, l_ph2, l_clr;
  always @(posedge clk) begin l_pop <= rst_n && pop; l_ob <= ob; l_async <= m_async; l_ov <= ov; l_hb <= hb; l_ph2 <= ph2; l_clr <= clr || !rst_n; end
  always @* if (rst_n && past2) begin
    if (l_pop) level: assert (l_async ? ov == l_ob : (ov == !l_ob && hb == l_ob && !ph2));
    if (!l_pop && !l_clr) begin
      if (l_async) hold: assert (ov == l_ov);
      else if (!ph2) first_half: assert (ov == l_ov && hb == l_hb);
      else if (!l_ph2) second_half: assert (ov == l_hb);
    end
  end
  // A parity bit is flipped exactly if an odd number of bits of its character were.
  reg odd;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) odd <= 1'b0;
    else if (clr) odd <= 1'b0;
    else if (pop_cov) odd <= odd ^ ob ^ b;
    else if (pop) odd <= 1'b0;
  always @* if (rst_n) begin
    counted: assert (pe == odd);
    if (pop && k == K_PAR) parity: assert ((ob ^ b) == odd);
  end
  // Every alarm reaches the host port.
  reg l_raise; always @(posedge clk or negedge rst_n) if (!rst_n) l_raise <= 1'b0; else l_raise <= raise;
  always @* if (rst_n) passed_on: assert (alarm_o == l_raise);
  // reachability: the proofs are not about an empty set
  always @(posedge clk) if (rst_n && past) begin
    c_edit: cover (pop_cov && e_bit && !m_tx);
    c_pay: cover (pop_cov && flushing && flip && !m_tx);
    c_paid: cover (was_fl && !flushing && touched && !m_tx && aligned);
    c_kept: cover (frame_done && !m_tx && changed && !named && !raised && !raise);      // a frame corrected in its last WIDTH bits, no alarm
    c_early: cover (frame_done && !m_tx && raised && !raise && A == B && changed && !named);  // valid, yet changed where nobody asked: only the alarm tells
  end
`endif
endmodule
