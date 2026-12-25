// SPDX-License-Identifier: Apache-2.0
// PC link: one UART carries SPI transfers for the chip's host port and accesses to the board's own registers.
//   A5 n d1..dn         one SPI transfer of n bytes (0 means 256) with chip select low; the reply is n bytes
//   B0 a d3 d2 d1 d0    write board register a, most significant byte first; the reply is 06
//   B1 a                read board register a; the reply is 4 bytes, most significant first
// A pause of 2^TO clocks inside a command cancels it, so the PC can always start again.
`default_nettype none
module pc_link #(parameter DIV = 521, parameter HALF = 6, parameter TO = 22) (
    input  wire        clk, input wire rst_n,
    input  wire        rx, output wire tx,
    output reg         sck, output reg mosi, output reg csn, input wire miso,
    output reg         reg_we, output reg [4:0] reg_a, output reg [31:0] reg_d, input wire [31:0] reg_q
);
  // ---- UART receiver, 8N1
  reg [2:0]  rs; reg [15:0] rt; reg [3:0] rn; reg [7:0] rd; reg rv, rbusy;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin rs <= 3'b111; rt <= 0; rn <= 0; rd <= 0; rv <= 0; rbusy <= 0; end
    else begin
      rs <= {rs[1:0], rx}; rv <= 1'b0;
      if (!rbusy) begin if (!rs[2]) begin rbusy <= 1'b1; rn <= 4'd0; rt <= DIV / 2 - 1; end end
      else if (rt != 16'd0) rt <= rt - 16'd1;
      else begin
        rt <= DIV - 1; rn <= rn + 4'd1;
        if (rn == 4'd0) begin if (rs[2]) rbusy <= 1'b0; end          // not a start bit after all
        else if (rn <= 4'd8) rd <= {rs[2], rd[7:1]};
        else begin rbusy <= 1'b0; rv <= rs[2]; end                   // a byte with a bad stop bit is dropped
      end
    end

  // ---- UART transmitter with a 16-byte queue
  reg [7:0]  fm [0:15]; reg [3:0] fw, fr;
  reg        tpush; reg [7:0] tbyte;
  reg [9:0]  ts; reg [3:0] tn; reg [15:0] tt;
  assign tx = ts[0];
  always @(posedge clk) if (tpush) fm[fw] <= tbyte;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin fw <= 0; fr <= 0; ts <= 10'h3FF; tn <= 0; tt <= 0; end
    else begin
      if (tpush) fw <= fw + 4'd1;
      if (tn == 4'd0) begin
        if (fw != fr) begin ts <= {1'b1, fm[fr], 1'b0}; fr <= fr + 4'd1; tn <= 4'd10; tt <= DIV - 1; end
      end else if (tt != 16'd0) tt <= tt - 16'd1;
      else begin tt <= DIV - 1; tn <= tn - 4'd1; ts <= {1'b1, ts[9:1]}; end
    end

  // ---- commands
  localparam IDLE = 4'd0, LEN = 4'd1, NEXT = 4'd2, SHIFT = 4'd3, DONE = 4'd4, WADR = 4'd5, WDAT = 4'd6, RADR = 4'd7, RDAT = 4'd8;
  reg [3:0]  st; reg [8:0] left; reg [7:0] sh; reg [2:0] bc; reg [7:0] hc; reg [TO:0] quiet; reg [31:0] out;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      st <= IDLE; left <= 0; sh <= 0; bc <= 0; hc <= 0; quiet <= 0; out <= 0; tpush <= 0; tbyte <= 0;
      sck <= 0; mosi <= 0; csn <= 1'b1; reg_we <= 0; reg_a <= 0; reg_d <= 0;
    end else begin
      tpush <= 1'b0; reg_we <= 1'b0;
      quiet <= (st == IDLE || rv) ? {(TO + 1){1'b0}} : quiet + 1'b1;
      if (hc != 8'd0) hc <= hc - 8'd1;
      case (st)
        IDLE: if (rv) case (rd) 8'hA5: st <= LEN; 8'hB0: st <= WADR; 8'hB1: st <= RADR; default: ; endcase
        LEN:  if (rv) begin left <= {rd == 8'd0, rd}; csn <= 1'b0; st <= NEXT; end
        NEXT: if (rv) begin sh <= rd; mosi <= rd[7]; bc <= 3'd0; hc <= HALF - 1; st <= SHIFT; end
        SHIFT: if (hc == 8'd0) begin
          hc <= HALF - 1;
          if (!sck) begin sck <= 1'b1; sh <= {sh[6:0], miso}; end
          else begin
            sck <= 1'b0; mosi <= sh[7]; bc <= bc + 3'd1;
            if (bc == 3'd7) begin
              tpush <= 1'b1; tbyte <= sh; left <= left - 9'd1; st <= (left == 9'd1) ? DONE : NEXT;
            end
          end
        end
        DONE: if (hc == 8'd0) begin csn <= 1'b1; st <= IDLE; end
        WADR: if (rv) begin reg_a <= rd[4:0]; left <= 9'd4; st <= WDAT; end
        WDAT: if (rv) begin
          reg_d <= {reg_d[23:0], rd}; left <= left - 9'd1;
          if (left == 9'd1) begin reg_we <= 1'b1; tpush <= 1'b1; tbyte <= 8'h06; st <= IDLE; end
        end
        RADR: if (rv) begin reg_a <= rd[4:0]; left <= 9'd5; hc <= 8'd2; st <= RDAT; end
        RDAT: if (hc == 8'd0) begin
          left <= left - 9'd1;
          if (left == 9'd5) out <= reg_q;
          else begin tpush <= 1'b1; tbyte <= out[31:24]; out <= {out[23:0], 8'd0}; if (left == 9'd1) st <= IDLE; end
        end
        default: st <= IDLE;
      endcase
      if (quiet[TO]) begin st <= IDLE; csn <= 1'b1; sck <= 1'b0; end
    end
endmodule
