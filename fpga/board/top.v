// SPDX-License-Identifier: Apache-2.0
// Lattice ECP5 Evaluation Board: 12 MHz in, 60 MHz inside. Two serial inputs, the pin header and the board's own USB chip; an
// unused one idles high.
`default_nettype none
module top #(parameter DIV = 521, parameter TO = 22) (
    input  wire clk_in, input wire uart_rx, output wire uart_tx, input wire uart_rx2, output wire uart_tx2,
    input  wire [4:0] ui, output wire [5:0] uo, inout wire [7:0] uio,
    output wire eth_p, output wire eth_n, output wire gen_o, input wire mon_i, output wire [5:0] led_n
);
  wire clk, lock;
  pll pll_i (.clkin(clk_in), .clkout0(clk), .locked(lock));
  reg [7:0] up = 8'd0;                    // reset ends 128 clocks after the PLL has locked
  always @(posedge clk or negedge lock) if (!lock) up <= 8'd0; else if (!up[7]) up <= up + 8'd1;
  reg [2:0] rx1, rx2;
  always @(posedge clk) begin rx1 <= {rx1[1:0], uart_rx}; rx2 <= {rx2[1:0], uart_rx2}; end
  wire [7:0] o, oe;
  wire [3:0] led;
  wire       irq, tx;
  ss_fpga #(.DIV(DIV), .TO(TO)) core (.clk(clk), .rst_n(up[7]), .uart_rx(rx1[2] & rx2[2]), .uart_tx(tx), .ui(ui), .uo(uo),
    .uio_i(uio), .uio_o(o), .uio_oe(oe), .eth_p(eth_p), .eth_n(eth_n), .gen_o(gen_o), .mon_i(mon_i), .irq(irq), .led(led));
  assign uart_tx = tx;
  assign uart_tx2 = tx;
  assign led_n = ~{irq, lock, led};       // the board's lights are on at 0
  genvar g;
  generate for (g = 0; g < 8; g = g + 1) begin : pad assign uio[g] = oe[g] ? o[g] : 1'bz; end endgenerate
endmodule
