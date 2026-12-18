// Memories whose contents are unconstrained: every program and all data at once.
module ss_imem (input wire clk, input wire en, input wire we, input wire [8:0] addr, input wire [31:0] d, output reg [31:0] q);
  (* anyseq *) wire [31:0] f; always @(posedge clk) q <= f; endmodule
module ss_dmem (input wire clk, input wire en, input wire we, input wire [9:0] addr, input wire [15:0] d, output reg [15:0] q);
  (* anyseq *) wire [15:0] f; always @(posedge clk) q <= f; endmodule
