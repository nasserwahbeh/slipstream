// SPDX-License-Identifier: Apache-2.0
// Slipstream: programmable protocol engine that can rewrite live traffic. Tiny Tapeout top level.
`default_nettype none

module tt_um_nwahbeh_slipstream (
    input  wire [7:0] ui_in, output wire [7:0] uo_out,
    input  wire [7:0] uio_in, output wire [7:0] uio_out, output wire [7:0] uio_oe,
    input  wire ena, input wire clk, input wire rst_n
);
  // assert reset at once, release it on a clock edge
  /* verilator lint_off SYNCASYNCNET */
  reg [1:0] rs;
  /* verilator lint_on SYNCASYNCNET */
  always @(posedge clk or negedge rst_n) if (!rst_n) rs <= 2'b00; else rs <= {rs[0], 1'b1};
  wire rn = rs[1];

  wire [13:0] v, e; wire [7:0] od; wire irq, miso;
  wire [3:0] start, stop, lown, run, qfull, qempty, on;
  wire [35:0] entry, pc; wire [55:0] mask;
  wire attn, irqclr, im_req, im_we, im_ack, dm_req, dm_we, dm_ack, push, push_ack, pop;
  wire [8:0] im_addr; wire [31:0] im_d, im_q; wire [9:0] dm_addr; wire [15:0] dm_d, dm_q, push_d;
  wire [1:0] push_t, alarm; wire [17:0] oq;

  ss_host host (.clk(clk), .rst_n(rn), .sck_i(ui_in[0]), .mosi_i(ui_in[1]), .csn_i(ui_in[2]), .miso(miso),
    .start(start), .stop(stop), .entry(entry), .mask(mask), .lown(lown), .irqclr(irqclr), .run(run), .pc(pc), .irq(irq),
    .im_req(im_req), .im_we(im_we), .im_addr(im_addr), .im_d(im_d), .im_ack(im_ack), .im_q(im_q),
    .dm_req(dm_req), .dm_we(dm_we), .dm_addr(dm_addr), .dm_d(dm_d), .dm_ack(dm_ack), .dm_q(dm_q),
    .push(push), .push_t(push_t), .push_d(push_d), .push_ack(push_ack), .qfull(qfull), .qempty(qempty),
    .pop(pop), .oq(oq), .on(on), .lane_alarm(alarm), .attn(attn));

  ss_core core (.clk(clk), .rst_n(rn), .pin_i({ui_in[7:3], uio_in}), .pin_v(v), .pin_e(e), .pin_od(od), .irq(irq),
    .h_start(start), .h_stop(stop), .h_entry(entry), .h_mask(mask), .h_lown(lown), .h_irqclr(irqclr), .h_run(run), .h_pc(pc),
    .h_im_req(im_req), .h_im_we(im_we), .h_im_addr(im_addr), .h_im_d(im_d), .h_im_ack(im_ack), .h_im_q(im_q),
    .h_dm_req(dm_req), .h_dm_we(dm_we), .h_dm_addr(dm_addr), .h_dm_d(dm_d), .h_dm_ack(dm_ack), .h_dm_q(dm_q),
    .h_push(push), .h_push_t(push_t), .h_push_d(push_d), .h_push_ack(push_ack), .h_qfull(qfull), .h_qempty(qempty),
    .h_pop(pop), .h_out(oq), .h_outn(on), .h_alarm(alarm));

  assign uo_out = {v[13:8], attn, miso};
  assign uio_out = v[7:0];
  assign uio_oe = e[7:0];
  wire _unused = &{1'b0, ena, e[13:8], od};
endmodule
