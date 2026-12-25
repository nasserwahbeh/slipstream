// SPDX-License-Identifier: Apache-2.0
// The unchanged chip, a link to a PC, and the judge that sends it frames and checks every bit that comes back. One 60 MHz clock.
//
// Board registers (32 bit)
//   0 rw  control: 0 judge runs, 1 ui3 from the judge, 2 ui3 from the chip's own uo5, 3 judge listens to uo2 inside the FPGA
//         (else to the pin mon_i), 4 judge listens to itself, 5 damage a quarter of the frames,
//         6 a quarter of the frames must pass untouched, 15:8 random extra length mask, 31:16 gap in bit times
//   1 r   0x53534631, "SSF1".   1 w  clears the counters
//   2 w   resets the chip.      2 r  bit 0 judge busy, 1 the chip has an interrupt or an alarm
//   3 r   delay: 15:8 largest, 7:0 smallest, in clocks, from the last start-of-frame edge sent to the same edge decoded
//   4 r   seconds the judge has been running since the last clear
//   8-14 r   sent, ok_good, ok_bad, forged, lost, wrong, missing
`default_nettype none
module ss_fpga #(parameter DIV = 521, parameter TO = 22) (    // DIV: clocks per serial bit, 115200 baud. TO: see pc_link.v
    input  wire       clk, input wire rst_n,
    input  wire       uart_rx, output wire uart_tx,
    input  wire [4:0] ui,                         // chip ui[7:3]
    output wire [5:0] uo,                         // chip uo[7:2]
    input  wire [7:0] uio_i, output wire [7:0] uio_o, output wire [7:0] uio_oe,
    output wire       eth_p, output wire eth_n,   // uo2 and uo3 again, on pins that can drive a cable
    output wire       gen_o, input wire mon_i,    // the judge's own output and input, for a loop through real pins
    output wire       irq,                        // chip uo1
    output wire [3:0] led                         // heartbeat, judge busy, frames good and no error, any error
);
  wire sck, mosi, csn, miso, we;
  wire [4:0]  ra;
  wire [31:0] rdw;
  reg  [31:0] rq;
  pc_link #(.DIV(DIV), .TO(TO)) link (.clk(clk), .rst_n(rst_n), .rx(uart_rx), .tx(uart_tx), .sck(sck), .mosi(mosi), .csn(csn),
    .miso(miso), .reg_we(we), .reg_a(ra), .reg_d(rdw), .reg_q(rq));

  localparam [25:0] SECOND = 26'd59_999_999;
  reg [31:0] ctl, secs;
  reg [25:0] pre, beat;
  reg [3:0]  hold;                                // reset of the chip
  reg        clr, chip_rst_n;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      ctl <= 32'h0060_0000; clr <= 1'b0; hold <= 4'd15; secs <= 0; pre <= 0; beat <= 0; chip_rst_n <= 1'b0;
    end else begin
      beat <= beat + 26'd1;
      clr <= we && ra == 5'd1;
      if (we && ra == 5'd0) ctl <= rdw;
      if (we && ra == 5'd2) hold <= 4'd15; else if (hold != 4'd0) hold <= hold - 4'd1;
      chip_rst_n <= hold == 4'd0;
      if (clr) begin secs <= 0; pre <= 0; end
      else if (ctl[0]) begin
        pre <= (pre == SECOND) ? 26'd0 : pre + 26'd1;
        if (pre == SECOND) secs <= secs + 32'd1;
      end
    end

  wire [7:0] cuo;
  wire gen, busy;
  wire ui3 = ctl[1] ? gen : ctl[2] ? cuo[5] : ui[0];
  tt_um_nwahbeh_slipstream chip (.ui_in({ui[4:1], ui3, csn, mosi, sck}), .uo_out(cuo), .uio_in(uio_i), .uio_out(uio_o),
    .uio_oe(uio_oe), .ena(1'b1), .clk(clk), .rst_n(chip_rst_n));
  assign miso = cuo[0];
  assign irq = cuo[1];
  assign uo = cuo[7:2];
  assign eth_p = cuo[2];
  assign eth_n = cuo[3];
  assign gen_o = gen;

  wire [31:0] ok_good, ok_bad, forged, lost, wrong, missing, sent;
  wire [7:0]  lat_min, lat_max;
  eth_judge judge (.clk(clk), .rst_n(rst_n), .run(ctl[0]), .clear(clr), .bad_en(ctl[5]), .other_en(ctl[6]), .lenmask(ctl[15:8]),
    .gap(ctl[31:16]), .line_o(gen), .line_i(ctl[4] ? gen : ctl[3] ? cuo[2] : mon_i),
    .ok_good(ok_good), .ok_bad(ok_bad), .forged(forged), .lost(lost), .wrong(wrong), .missing(missing), .sent(sent),
    .lat_min(lat_min), .lat_max(lat_max), .busy(busy));

  always @* case (ra)
    5'd0:  rq = ctl;
    5'd1:  rq = 32'h5353_4631;
    5'd2:  rq = {30'd0, irq, busy};
    5'd3:  rq = {16'd0, lat_max, lat_min};
    5'd4:  rq = secs;
    5'd8:  rq = sent;
    5'd9:  rq = ok_good;
    5'd10: rq = ok_bad;
    5'd11: rq = forged;
    5'd12: rq = lost;
    5'd13: rq = wrong;
    5'd14: rq = missing;
    default: rq = 32'd0;
  endcase

  reg err;
  always @(posedge clk or negedge rst_n) if (!rst_n) err <= 1'b0; else err <= |{forged, lost, wrong, missing};
  assign led = {err, ok_good != 32'd0 && !err, busy, beat[25]};
endmodule
