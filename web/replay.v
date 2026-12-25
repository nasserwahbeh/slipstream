// SPDX-License-Identifier: Apache-2.0
// Repeats a run of the playground in Icarus Verilog, for test.mjs. Every line of the file +run holds what the chip got at one moment
// and what it gave, as sim.cpp logged them: {uio_in, ui_in, 6'b0, rst_n, clk} and {uio_oe, uio_out, uo_out}.
`default_nettype none
`timescale 1ns / 1ps
module replay;
  reg clk, rst_n;
  reg [7:0] ui_in, uio_in;
  wire [7:0] uo_out, uio_out, uio_oe;
  tt_um_nwahbeh_slipstream chip (.ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in), .uio_out(uio_out), .uio_oe(uio_oe),
      .ena(1'b1), .clk(clk), .rst_n(rst_n));

  reg [8*500-1:0] name;
  reg [31:0] in, want;
  wire [23:0] wrong = {uio_oe, uio_out, uo_out} ^ want[23:0];
  integer file, moments = 0, different = 0, unknown = 0, first = -1;
  initial begin
    if (!$value$plusargs("run=%s", name)) $finish;
    file = $fopen(name, "r");
    while ($fscanf(file, "%h %h\n", in, want) == 2) begin
      {uio_in, ui_in, rst_n} = {in[23:8], in[1]};
      #1 clk = in[0];
      #1;
      if (|wrong === 1'b1) begin                    // at least one known bit differs
        different = different + 1;
        if (first < 0) first = moments;
      end else if (|wrong !== 1'b0)                 // X: Icarus does not know the bit
        unknown = unknown + 1;
      moments = moments + 1;
    end
    $display("{\"moments\": %0d, \"different\": %0d, \"first\": %0d, \"unknown\": %0d}", moments, different, first, unknown);
    $finish;
  end
endmodule
