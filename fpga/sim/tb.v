// Simulation of the whole board design: crystal, a model of the PLL, pull-ups, and the two jumper wires of the outer loop.
`default_nettype none
`timescale 1ns / 1ps
module tb;
  reg xtal = 0, rx = 1, jumper = 0;
  reg [4:0] ui = 5'b11111;
  reg [7:0] uio_low = 0;
  wire tx, tx2, eth_p, eth_n, gen_o;
  wire [5:0] uo, led_n;
  wire [7:0] uio;
  always #41.667 xtal = ~xtal;                       // 12 MHz
  genvar g;
  generate for (g = 0; g < 8; g = g + 1) begin : pu pullup (uio[g]); assign uio[g] = uio_low[g] ? 1'b0 : 1'bz; end endgenerate
  wire modbus_out = uo[0];
  // a serial bit takes 12 clocks instead of 521, so that a simulation ends the same day
  top #(.DIV(12), .TO(16)) dut (.clk_in(xtal), .uart_rx(rx), .uart_tx(tx), .uart_rx2(1'b1), .uart_tx2(tx2),
    .ui({ui[4:1], jumper ? gen_o : ui[0]}), .uo(uo), .uio(uio), .eth_p(eth_p), .eth_n(eth_n), .gen_o(gen_o),
    .mon_i(jumper ? uo[0] : 1'b1), .led_n(led_n));
endmodule

module pll (input wire clkin, output reg clkout0, output reg locked);
  initial begin clkout0 = 0; locked = 0; #1000 locked = 1; end
  always #8.3333 clkout0 = ~clkout0;                 // 60 MHz
endmodule
