// SPDX-License-Identifier: Apache-2.0
// Line-rate judge for live rewriting. It sends random UDP messages as 10 Mbit/s Manchester (6 clocks per bit at 60 MHz),
// damages some of them, listens to what comes back, and counts. It shares no logic with the chip.
//   good in, good out, contents exactly as expected    ok_good
//   bad in, bad out                                    ok_bad
//   bad in, GOOD out                                   forged   (must stay 0)
//   good in, bad out                                   lost     (must stay 0)
//   good in, good out, wrong contents                  wrong    (must stay 0)
//   nothing came out                                   missing  (must stay 0)
// Messages to UDP port 5000 must come back with bytes 50 to 53 equal to DE AD BE EF. With other_en, one frame in four must come back
// untouched: it goes to port 5001, is TCP, is a fragment, or has a UDP checksum.
`default_nettype none
module eth_judge (
    input  wire        clk, input wire rst_n,
    input  wire        run, input wire clear, input wire bad_en, input wire other_en,
    input  wire [7:0]  lenmask,           // random extra length, 0 gives 64-byte frames
    input  wire [15:0] gap,               // idle bit times between frames, 96 is the Ethernet minimum
    output reg         line_o, input wire line_i,
    output reg [31:0]  ok_good, output reg [31:0] ok_bad, output reg [31:0] forged, output reg [31:0] lost,
    output reg [31:0]  wrong, output reg [31:0] missing, output reg [31:0] sent,
    output reg [7:0]   lat_min, output reg [7:0] lat_max, output wire busy
);
  localparam [31:0] POLY = 32'h04C1_1DB7, GOOD = 32'hC704_DD7B;
  function [31:0] crc1(input [31:0] c, input b); crc1 = {c[30:0], 1'b0} ^ ((c[31] ^ b) ? POLY : 32'd0); endfunction

  // free-running random bits: x^64 + x^63 + x^61 + x^60 + 1, one step per clock
  reg [63:0] r;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) r <= 64'h1D87_2B41_A9C3_E5F7; else r <= {r[62:0], r[63] ^ r[62] ^ r[60] ^ r[59]};

  // ---- sender
  localparam GAP = 2'd0, PRE = 2'd1, DATA = 2'd2, FCS = 2'd3;
  reg [1:0]  s;
  reg [2:0]  phase;                       // clock within a bit
  reg [15:0] wait_bits;
  reg [5:0]  pre_bit;
  reg [9:0]  byte_i;  reg [2:0] bit_i;  reg [7:0] cur_byte;  reg [4:0] fcs_bit;
  reg [15:0] len;     reg edited, bad;  reg [8:0] bad_at;    reg [13:0] bitno;   reg [1:0] kind;
  reg [31:0] crc_right, crc_sent;
  reg        sent_good, pend, tx_end;   reg [13:0] sent_bits;
  wire       bit_end = phase == 3'd5;
  wire [9:0] last = len[9:0] + 10'd13;                               // index of the last byte before the FCS
  function [7:0] body(input [9:0] i, input [7:0] rnd, input [15:0] l, input t, input [1:0] k);
    case (i)
      10'd12: body = 8'h08;   10'd13: body = 8'h00;   10'd14: body = 8'h45;   10'd15: body = 8'h00;
      10'd16: body = l[15:8]; 10'd17: body = l[7:0];
      10'd20: body = {1'b0, rnd[6], !t && k == 2'd1, 5'd0};   10'd21: body = 8'h00;        // "do not fragment" at random
      10'd23: body = (!t && k == 2'd2) ? 8'd6 : 8'd17;
      10'd36: body = 8'h13;   10'd37: body = (!t && k == 2'd0) ? 8'h89 : 8'h88;
      10'd40: body = 8'h00;   10'd41: body = {7'd0, !t && k == 2'd3};
      default: body = rnd;
    endcase
  endfunction
  wire       right = (s == FCS) ? ~crc_right[31] : cur_byte[bit_i];  // the correct bit
  reg        flip;                                                   // damage: one chosen bit, and others at random
  wire       wire_bit = right ^ flip;
  wire       in_frame = s == DATA || s == FCS;
  wire       pre_level = (pre_bit == 6'd63) ? 1'b1 : ~pre_bit[0];    // 1010...1011
  wire       level = (s == PRE) ? pre_level : wire_bit;
  wire [31:0] edit = 32'hEFBE_ADDE;
  wire       in_edit = edited && s == DATA && byte_i >= 10'd50 && byte_i <= 10'd53;
  wire [1:0] edit_i = byte_i[1:0] - 2'd2;
  wire       expected = in_edit ? edit[{edit_i, bit_i}] : right;     // what must come out
  assign busy = s != GAP || pend;

  // expected bits wait here until they come back
  reg [1:0]  store [0:127];
  reg [6:0]  sw, sr;
  always @(posedge clk) if (in_frame && bit_end) store[sw] <= {s == DATA, expected};

  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      s <= GAP; phase <= 0; wait_bits <= 0; pre_bit <= 0; byte_i <= 0; bit_i <= 0; cur_byte <= 0; fcs_bit <= 0; len <= 0;
      edited <= 0; kind <= 0; bad <= 0; bad_at <= 0; bitno <= 0; crc_right <= 0; crc_sent <= 0; sent_good <= 0; sent_bits <= 0;
      tx_end <= 0; line_o <= 1'b1; flip <= 0; sw <= 0;
    end else begin
      tx_end <= 1'b0;
      phase <= bit_end ? 3'd0 : phase + 3'd1;
      line_o <= (s == GAP) ? 1'b1 : (phase < 3'd3) ? ~level : level;
      if (bit_end) begin
        flip <= 1'b0;
        case (s)
          GAP:
            if (wait_bits != 16'd0) wait_bits <= wait_bits - 16'd1;
            else if (run) begin
              s <= PRE; pre_bit <= 6'd0; len <= 16'd46 + {8'd0, r[7:0] & lenmask};
              edited <= !(other_en && r[9:8] == 2'd0); kind <= r[14:13]; bad <= bad_en && r[12:11] == 2'd0; bad_at <= r[24:16];
            end
          PRE: begin
            pre_bit <= pre_bit + 6'd1; byte_i <= 10'd0; bit_i <= 3'd0; bitno <= 14'd0; sw <= 7'd0;
            crc_right <= 32'hFFFF_FFFF; crc_sent <= 32'hFFFF_FFFF;
            if (pre_bit == 6'd63) begin s <= DATA; cur_byte <= body(10'd0, r[31:24], len, edited, kind); flip <= bad && bad_at == 9'd0; end
          end
          default: begin
            sw <= sw + 7'd1; bitno <= bitno + 14'd1; crc_sent <= crc1(crc_sent, wire_bit);
            flip <= bad && (bitno + 14'd1 == {5'd0, bad_at} || r[40:32] == 9'd0);
            if (s == DATA) begin
              crc_right <= crc1(crc_right, right); bit_i <= bit_i + 3'd1;
              if (bit_i == 3'd7) begin
                byte_i <= byte_i + 10'd1; cur_byte <= body(byte_i + 10'd1, r[31:24], len, edited, kind);
                if (byte_i == last) begin s <= FCS; fcs_bit <= 5'd0; end
              end
            end else begin
              crc_right <= {crc_right[30:0], 1'b0}; fcs_bit <= fcs_bit + 5'd1;
              if (fcs_bit == 5'd31) begin
                s <= GAP; wait_bits <= gap; flip <= 1'b0; tx_end <= 1'b1;
                sent_good <= crc1(crc_sent, wire_bit) == GOOD; sent_bits <= bitno + 14'd1;
              end
            end
          end
        endcase
      end
    end
  wire start = s == GAP && bit_end && wait_bits == 16'd0 && run;
  wire sfd_out = s == PRE && pre_bit == 6'd63 && phase == 3'd3;      // the last start-of-frame edge leaves next clock

  // ---- receiver: keeps the edges nearest to mid-bit, the level after such an edge is the bit
  reg [2:0]  i;                           // synchronizer
  reg [3:0]  age;                         // clocks since the last mid-bit edge
  reg        in_rx, differs;
  reg [7:0]  sh, delay;
  reg [31:0] crc_rx;
  reg [13:0] rx_bits;
  wire       take = (i[1] ^ i[2]) && age >= 4'd5, b = i[1];
  wire       rx_end = in_rx && age == 4'd11;
  wire       rx_good = crc_rx == GOOD, same = !differs && rx_bits == sent_bits;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      i <= 3'b111; age <= 4'd15; in_rx <= 0; sh <= 0; crc_rx <= 0; rx_bits <= 0; differs <= 0; sr <= 0; delay <= 0; pend <= 0;
      ok_good <= 0; ok_bad <= 0; forged <= 0; lost <= 0; wrong <= 0; missing <= 0; sent <= 0; lat_min <= 8'hFF; lat_max <= 0;
    end else begin
      i <= {i[1:0], line_i};
      if (take) age <= 4'd1; else if (age != 4'd15) age <= age + 4'd1;
      if (sfd_out) delay <= 8'd0; else if (delay != 8'hFF) delay <= delay + 8'd1;
      if (take) begin
        sh <= {sh[6:0], b};
        if (!in_rx) begin
          if ({sh[6:0], b} == 8'b1010_1011) begin
            in_rx <= 1'b1; crc_rx <= 32'hFFFF_FFFF; rx_bits <= 0; differs <= 0; sr <= 0;
            if (delay < lat_min) lat_min <= delay;
            if (delay > lat_max) lat_max <= delay;
          end
        end else begin
          crc_rx <= crc1(crc_rx, b); rx_bits <= rx_bits + 14'd1; sr <= sr + 7'd1;
          if (store[sr][1] && store[sr][0] != b) differs <= 1'b1;
        end
      end
      if (rx_end) begin
        in_rx <= 1'b0; sh <= 8'd0; pend <= 1'b0;
        if (pend) case ({sent_good, rx_good})
          2'b11: if (same) ok_good <= ok_good + 32'd1; else wrong <= wrong + 32'd1;
          2'b10: lost <= lost + 32'd1;
          2'b01: forged <= forged + 32'd1;
          2'b00: ok_bad <= ok_bad + 32'd1;
        endcase
      end
      if (tx_end) begin pend <= 1'b1; sent <= sent + 32'd1; end
      if (start && pend) begin missing <= missing + 32'd1; pend <= 1'b0; end
      if (clear) begin
        ok_good <= 0; ok_bad <= 0; forged <= 0; lost <= 0; wrong <= 0; missing <= 0; sent <= 0; lat_min <= 8'hFF; lat_max <= 0;
      end
    end
endmodule
