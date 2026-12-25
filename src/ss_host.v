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
    output reg         pop, input wire [17:0] oq, input wire [3:0] on,
    input  wire [1:0]  lane_alarm,
    output reg         attn             // pin uo[1]: an interrupt or an alarm waits for the host
);
  localparam [1:0] HEADER = 2'd0, DUMMY = 2'd1, DATA = 2'd2;                                  // phases of a transfer
  localparam [2:0] SP_PROG = 3'd0, SP_DATA = 3'd1, SP_REGS = 3'd2, SP_QUEUE = 3'd3;            // address spaces
  reg [2:0] sck; reg [1:0] mosi, csn;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin sck <= 0; mosi <= 0; csn <= 2'b11; end
    else begin sck <= {sck[1:0], sck_i}; mosi <= {mosi[0], mosi_i}; csn <= {csn[0], csn_i}; end
  wire up = sck[1] && !sck[2], dn = !sck[1] && sck[2];

  reg [4:0]  n;                 // bits into the current phase
  reg [1:0]  st;
  reg [15:0] si, so;
  reg        wr;
  reg [2:0]  sp;
  reg [11:0] ad, rad;
  reg        refused, hdr, hval, ndat, cdat;   // ndat: prefetched word is queue data, cdat: the word on the wire is
  reg [1:0]  alarm;             // a lane let a frame out other than promised. Set by the lane, cleared here and by nothing else
  reg [15:0] rdq;
  wire [15:0] sn = {si[14:0], mosi[1]};

  always @(posedge clk or negedge rst_n) if (!rst_n) attn <= 1'b0; else attn <= irq || (alarm != 2'd0);

  assign im_addr = rad[9:1];
  assign dm_addr = rad[9:0];

  reg [15:0] rr;
  always @* begin
    rr = 16'd0;
    case (rad[4:0])
      5'd0: rr = {12'b0, run};                                     // RUN
      5'd1: rr = {1'b0, alarm, refused, on, 3'b0, irq, ~run};      // status
      5'd2: rr = {8'b0, qempty, qfull};
      5'd3: rr = 16'h5353;                                         // ID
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
      refused <= 0; alarm <= 0; hdr <= 0; hval <= 0; ndat <= 0; cdat <= 0; rdq <= 0; im_rd <= 0; dm_rd <= 0; rq_start <= 0;
    end else begin
      start <= 0; stop <= 0; irqclr <= 0; pop <= 0; rq_start <= 0;
      im_rd <= im_ack && !im_we; dm_rd <= dm_ack && !dm_we;
      if (im_ack) im_req <= 0;
      if (dm_ack) dm_req <= 0;
      if (push_ack) begin push <= 0; if (qfull[push_t]) refused <= 1'b1; end   // a thread filled the queue since the check below
      if (im_rd) begin rdq <= rad[0] ? im_q[31:16] : im_q[15:0]; end
      if (dm_rd) rdq <= dm_q;

      // start a read of address rad
      if (rq_start) case (sp)
        SP_PROG: begin if (im_req) refused <= 1'b1; im_req <= 1'b1; im_we <= 1'b0; end
        SP_DATA: begin dm_req <= 1'b1; dm_we <= 1'b0; end
        SP_REGS: rdq <= rr;
        SP_QUEUE: if (!hdr) begin rdq <= {on != 4'd0, 1'b0, oq[17:16], 8'b0, on}; hdr <= 1'b1; hval <= (on != 4'd0); ndat <= 1'b0; end
              else begin rdq <= oq[15:0]; ndat <= hval; hdr <= 1'b0; end   // an entry that arrived after the header stays
        default: rdq <= 16'd0;
      endcase

      if (csn[1]) begin
        n <= 0; st <= HEADER; miso <= 0; hdr <= 0; hval <= 0; ndat <= 0; cdat <= 0;
        if (im_req && !im_we) im_req <= 0;       // abandon an unserved read
      end else begin
        if (up) begin
          si <= sn; n <= n + 5'd1;
          if (st == HEADER && n == 5'd15) begin
            wr <= sn[15]; sp <= sn[14:12]; ad <= sn[11:0]; n <= 0;
            if (sn[15]) st <= DATA;
            else begin st <= DUMMY; rad <= sn[11:0]; rq_start <= 1'b1; end
          end else if (st == DUMMY && n == 5'd7) begin st <= DATA; n <= 0; end
          else if (st == DATA && n == 5'd15) begin
            n <= 0;
            if (sp != SP_QUEUE) ad <= ad + 12'd1;
            if (wr) begin
              rad <= ad;
              case (sp)
                SP_PROG: if (!ad[0]) im_d[15:0] <= sn;                  // low half first; the high half starts the write
                      else if (&run) refused <= 1'b1;      // every thread runs, so no slot will come: do not leave the write waiting
                      else begin
                        if (im_req) refused <= 1'b1;
                        im_d[31:16] <= sn; im_req <= 1'b1; im_we <= 1'b1;
                      end
                SP_DATA: begin dm_d <= sn; dm_req <= 1'b1; dm_we <= 1'b1; if (dm_req) refused <= 1'b1; end
                SP_REGS: case (ad[4:0])
                  5'd0: begin start <= sn[3:0] & ~run; stop <= ~sn[3:0] & run; end
                  5'd1: begin irqclr <= sn[4]; if (sn[12]) refused <= 1'b0; alarm <= alarm & ~sn[14:13]; end
                  5'd4, 5'd5, 5'd6, 5'd7: entry[9*ad[1:0] +: 9] <= sn[8:0];
                  5'd8, 5'd9, 5'd10, 5'd11: mask[14*ad[1:0] +: 14] <= sn[13:0];
                  5'd12: lown <= sn[3:0];
                  default: ;
                endcase
                SP_QUEUE: begin push <= 1'b1; push_t <= ad[1:0]; push_d <= sn;
                            if (qfull[ad[1:0]] || push) refused <= 1'b1; end
                default: ;
              endcase
            end
          end
          // a queue entry is taken only once the host starts clocking it out
          if (st == DATA && cdat && n == 5'd0) pop <= 1'b1;
          // prefetch the next read word
          if (st == DATA && !wr && n == 5'd1) begin
            rad <= (sp == SP_QUEUE) ? ad : ad + 12'd1; rq_start <= 1'b1;
          end
        end
        if (dn && st == DATA) begin
          if (n == 5'd0) begin cdat <= ndat; miso <= rdq[15]; so <= {rdq[14:0], 1'b0}; end
          else begin miso <= so[15]; so <= {so[14:0], 1'b0}; end
        end
      end
      if (lane_alarm[0]) alarm[0] <= 1'b1;         // last, so that an alarm in the clock of a clear is not lost
      if (lane_alarm[1]) alarm[1] <= 1'b1;
    end
  wire _unused = &{1'b0, si[15], rad[11:10]};

`ifdef SS_PROVE
  // ---- a program write lands where it was sent or not at all, a lost push is reported, an alarm stays. SPI traffic is arbitrary, up to twice the allowed
  // speed. The assumptions are the core's side of the handshake: memory is served in the slot of a halted thread, threads halt at any time.
  reg past = 1'b0; always @(posedge clk) past <= 1'b1;
  reg [1:0] e_ph; reg [3:0] p_run, p_start; reg p_sck; reg [2:0] since_sck; (* anyseq *) wire thread_pushes;
  wire [1:0] e_tf = e_ph - 2'd1;
  always @(posedge clk or negedge rst_n) if (!rst_n) e_ph <= 2'd0; else e_ph <= e_ph + 2'd1;
  always @(posedge clk) begin
    p_run <= run; p_start <= start; p_sck <= sck_i;
    since_sck <= (sck_i != p_sck) ? 3'd1 : (since_sck == 3'd7) ? 3'd7 : since_sck + 3'd1;
  end
  always @* begin
    assume (rst_n == past);
    if (!rst_n) assume (run == 4'd0 && !sck_i && csn_i && !p_sck);
    assume (im_ack == (im_req && !run[e_tf]));
    assume (push_ack == (push && !thread_pushes));
    if (past) assume ((run & ~p_run & ~p_start) == 4'd0);
    if (past && since_sck < 3'd3) assume (sck_i == p_sck);
  end
  // the last program write that was accepted, and how long ago
  wire issue = up && !csn[1] && st == DATA && n == 5'd15 && wr && sp == SP_PROG && ad[0] && !(&run);
  reg [8:0] want; reg [31:0] want_d; reg [3:0] age;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin age <= 4'd15; want <= 9'd0; want_d <= 32'd0; end
    else if (issue) begin age <= 4'd0; want <= ad[9:1]; want_d <= {sn, im_d[15:0]}; end
    else if (age != 4'd15) age <= age + 4'd1;
  reg dropped;
  always @(posedge clk or negedge rst_n) if (!rst_n) dropped <= 1'b0; else dropped <= push_ack && qfull[push_t] && !(up && n == 5'd15);
  // an alarm is kept until the host writes a 1 to its bit in the status register
  wire [1:0] cleared = (up && !csn[1] && st == DATA && n == 5'd15 && wr && sp == SP_REGS && ad[4:0] == 5'd1) ? sn[14:13] : 2'd0;
  reg [1:0] must;
  always @(posedge clk or negedge rst_n) if (!rst_n) must <= 2'd0; else must <= lane_alarm | (alarm & ~cleared);
  always @* if (past && rst_n) begin
    kept: assert ((must & ~alarm) == 2'd0);
    if (im_ack && im_we) where: assert (im_addr == want && im_d == want_d);
    if (dropped) told: assert (refused);
    // what makes the first one inductive: an accepted write is served within 5 clocks, long before the next word is complete
    if (im_req && im_we) soon: assert (age < 4'd5);
    if (age < 4'd15) still: assert (n <= {1'b0, age} && wr && sp == SP_PROG && start == 4'd0 && !rq_start && im_addr == want && im_d == want_d);
  end
`endif
endmodule
