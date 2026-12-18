// SPDX-License-Identifier: Apache-2.0
// Host SPI port, mode 0, oversampled. See docs/SPEC.md section 7.
`default_nettype none

module ss_host (
    input  wire        clk, input wire rst_n,
    input  wire        sck_i, input wire mosi_i, input wire csn_i, output reg miso,
    output reg  [3:0]  start, output reg [3:0] stop,
    output reg  [35:0] entry, output reg [55:0] mask, output reg [3:0] lown, output reg irqclr,
    input  wire [3:0]  run, input wire [35:0] pc, input wire irq,
    output reg         im_req, output reg im_we, output wire [8:0] im_addr, output reg [31:0] im_d,
    input  wire        im_ack, input wire [31:0] im_q,
    output reg         dm_req, output reg dm_we, output wire [9:0] dm_addr, output reg [15:0] dm_d,
    input  wire        dm_ack, input wire [15:0] dm_q,
    output reg         push, output reg [1:0] push_t, output reg [15:0] push_d, input wire push_ack,
    input  wire [3:0]  qfull, input wire [3:0] qempty,
    output reg         pop, input wire [17:0] oq, input wire [3:0] on
);
  reg [2:0] sck; reg [1:0] mosi, csn;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin sck <= 0; mosi <= 0; csn <= 2'b11; end
    else begin sck <= {sck[1:0], sck_i}; mosi <= {mosi[0], mosi_i}; csn <= {csn[0], csn_i}; end
  wire up = sck[1] && !sck[2], dn = !sck[1] && sck[2];

  reg [4:0]  n;                 // bits into the current phase
  reg [1:0]  st;                // 0 header, 1 dummy byte, 2 data
  reg [15:0] si, so;
  reg        wr;
  reg [2:0]  sp;
  reg [11:0] ad, rad;
  reg        refused, hdr, hval, ndat, cdat;   // ndat: prefetched word is queue data, cdat: the word on the wire is
  reg [15:0] rdq;
  wire [15:0] sn = {si[14:0], mosi[1]};

  assign im_addr = rad[9:1];
  assign dm_addr = rad[9:0];

  reg [15:0] rr;
  always @* begin
    rr = 16'd0;
    case (rad[4:0])
      5'd0: rr = {12'b0, run};
      5'd1: rr = {3'b0, refused, on, 3'b0, irq, ~run};
      5'd2: rr = {8'b0, qempty, qfull};
      5'd3: rr = 16'h5353;
      5'd4, 5'd5, 5'd6, 5'd7: rr = {7'b0, entry[9*rad[1:0] +: 9]};
      5'd8, 5'd9, 5'd10, 5'd11: rr = {2'b0, mask[14*rad[1:0] +: 14]};
      5'd12: rr = {12'b0, lown};
      5'd16, 5'd17, 5'd18, 5'd19: rr = {7'b0, pc[9*rad[1:0] +: 9]};
      default: rr = 16'd0;
    endcase
  end

  reg im_rd, dm_rd, rq_start;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      miso <= 0; start <= 0; stop <= 0; entry <= 0; mask <= 0; lown <= 0; irqclr <= 0;
      im_req <= 0; im_we <= 0; im_d <= 0; dm_req <= 0; dm_we <= 0; dm_d <= 0;
      push <= 0; push_t <= 0; push_d <= 0; pop <= 0;
      n <= 0; st <= 0; si <= 0; so <= 0; wr <= 0; sp <= 0; ad <= 0; rad <= 0;
      refused <= 0; hdr <= 0; hval <= 0; ndat <= 0; cdat <= 0; rdq <= 0; im_rd <= 0; dm_rd <= 0; rq_start <= 0;
    end else begin
      start <= 0; stop <= 0; irqclr <= 0; pop <= 0; rq_start <= 0;
      im_rd <= im_ack && !im_we; dm_rd <= dm_ack && !dm_we;
      if (im_ack) im_req <= 0;
      if (dm_ack) dm_req <= 0;
      if (push_ack) push <= 0;
      if (im_rd) begin rdq <= rad[0] ? im_q[31:16] : im_q[15:0]; end
      if (dm_rd) rdq <= dm_q;

      // start a read of address rad
      if (rq_start) case (sp)
        3'd0: begin if (im_req) refused <= 1'b1; im_req <= 1'b1; im_we <= 1'b0; end
        3'd1: begin dm_req <= 1'b1; dm_we <= 1'b0; end
        3'd2: rdq <= rr;
        3'd3: if (!hdr) begin rdq <= {on != 4'd0, 1'b0, oq[17:16], 8'b0, on}; hdr <= 1'b1; hval <= (on != 4'd0); ndat <= 1'b0; end
              else begin rdq <= oq[15:0]; ndat <= hval; hdr <= 1'b0; end   // an entry that arrived after the header stays
        default: rdq <= 16'd0;
      endcase

      if (csn[1]) begin
        n <= 0; st <= 0; miso <= 0; hdr <= 0; hval <= 0; ndat <= 0; cdat <= 0;
        if (im_req && !im_we) im_req <= 0;       // abandon an unserved read
      end else begin
        if (up) begin
          si <= sn; n <= n + 5'd1;
          if (st == 2'd0 && n == 5'd15) begin
            wr <= sn[15]; sp <= sn[14:12]; ad <= sn[11:0]; n <= 0;
            if (sn[15]) st <= 2'd2;
            else begin st <= 2'd1; rad <= sn[11:0]; rq_start <= 1'b1; end
          end else if (st == 2'd1 && n == 5'd7) begin st <= 2'd2; n <= 0; end
          else if (st == 2'd2 && n == 5'd15) begin
            n <= 0;
            if (sp != 3'd3) ad <= ad + 12'd1;
            if (wr) begin
              rad <= ad;
              case (sp)
                3'd0: if (!ad[0]) im_d[15:0] <= sn;
                      else begin
                        if (im_req) refused <= 1'b1;
                        im_d[31:16] <= sn; im_req <= 1'b1; im_we <= 1'b1;
                      end
                3'd1: begin dm_d <= sn; dm_req <= 1'b1; dm_we <= 1'b1; if (dm_req) refused <= 1'b1; end
                3'd2: case (ad[4:0])
                  5'd0: begin start <= sn[3:0] & ~run; stop <= ~sn[3:0] & run; end
                  5'd1: begin irqclr <= sn[4]; if (sn[12]) refused <= 1'b0; end
                  5'd4, 5'd5, 5'd6, 5'd7: entry[9*ad[1:0] +: 9] <= sn[8:0];
                  5'd8, 5'd9, 5'd10, 5'd11: mask[14*ad[1:0] +: 14] <= sn[13:0];
                  5'd12: lown <= sn[3:0];
                  default: ;
                endcase
                3'd3: begin push <= 1'b1; push_t <= ad[1:0]; push_d <= sn;
                            if (qfull[ad[1:0]] || push) refused <= 1'b1; end
                default: ;
              endcase
            end
          end
          // a queue entry is taken only once the host starts clocking it out
          if (st == 2'd2 && cdat && n == 5'd0) pop <= 1'b1;
          // prefetch the next read word
          if (st == 2'd2 && !wr && n == 5'd1) begin
            rad <= (sp == 3'd3) ? ad : ad + 12'd1; rq_start <= 1'b1;
          end
        end
        if (dn && st == 2'd2) begin
          if (n == 5'd0) begin cdat <= ndat; miso <= rdq[15]; so <= {rdq[14:0], 1'b0}; end
          else begin miso <= so[15]; so <= {so[14:0], 1'b0}; end
        end
      end
    end
  wire _unused = &{1'b0, si[15], rad[11:10]};
endmodule
