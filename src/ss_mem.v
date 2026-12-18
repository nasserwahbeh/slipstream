// SPDX-License-Identifier: Apache-2.0
// SRAM wrappers. SS_SIMMEM swaps in plain arrays for fast co-simulation.
`default_nettype none
`ifdef SS_SIMMEM
module ss_imem (input wire clk, input wire en, input wire we, input wire [8:0] addr,
                input wire [31:0] d, output reg [31:0] q);
  reg [31:0] m [0:511];
  always @(posedge clk) if (en) begin if (we) m[addr] <= d; else q <= m[addr]; end
endmodule
module ss_dmem (input wire clk, input wire en, input wire we, input wire [9:0] addr,
                input wire [15:0] d, output reg [15:0] q);
  reg [15:0] m [0:1023];
  always @(posedge clk) if (en) begin if (we) m[addr] <= d; else q <= m[addr]; end
endmodule
`else
module ss_imem (input wire clk, input wire en, input wire we, input wire [8:0] addr,
                input wire [31:0] d, output wire [31:0] q);
  RM_IHPSG13_1P_512x32_c2_bm_bist sram (
      .A_CLK(clk), .A_MEN(en), .A_WEN(we), .A_REN(~we), .A_ADDR(addr), .A_DIN(d), .A_DLY(1'b1),
      .A_DOUT(q), .A_BM(32'hFFFFFFFF), .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0),
      .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0), .A_BIST_ADDR(9'd0), .A_BIST_DIN(32'd0), .A_BIST_BM(32'd0));
endmodule

module ss_dmem (input wire clk, input wire en, input wire we, input wire [9:0] addr,
                input wire [15:0] d, output wire [15:0] q);
  RM_IHPSG13_1P_1024x16_c2_bm_bist sram (
      .A_CLK(clk), .A_MEN(en), .A_WEN(we), .A_REN(~we), .A_ADDR(addr), .A_DIN(d), .A_DLY(1'b1),
      .A_DOUT(q), .A_BM(16'hFFFF), .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0),
      .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0), .A_BIST_ADDR(10'd0), .A_BIST_DIN(16'd0), .A_BIST_BM(16'd0));
endmodule
`endif
