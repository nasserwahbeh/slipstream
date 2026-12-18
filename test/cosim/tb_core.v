// Lock-step trace of the core. SS_SIMMEM replaces the SRAM macros with plain arrays.
`timescale 1ns/1ps
module tb_core;
  reg clk = 0, rst_n = 0; always #5 clk = ~clk;
  reg [12:0] pins; reg [3:0] start = 0; reg [12:0] stim [0:65535];
  reg [35:0] entry; reg [55:0] mask; reg [3:0] lown;
  wire [13:0] v, e; wire [7:0] od; wire irq; wire [35:0] pc; wire [3:0] run, onn; wire [17:0] oq;
  ss_core c (.clk(clk), .rst_n(rst_n), .pin_i(pins), .pin_v(v), .pin_e(e), .pin_od(od), .irq(irq),
    .h_start(start), .h_stop(4'd0), .h_entry(entry), .h_mask(mask), .h_lown(lown), .h_irqclr(1'b0), .h_run(run), .h_pc(pc),
    .h_im_req(1'b0), .h_im_we(1'b0), .h_im_addr(9'd0), .h_im_d(32'd0), .h_im_ack(), .h_im_q(),
    .h_dm_req(1'b0), .h_dm_we(1'b0), .h_dm_addr(10'd0), .h_dm_d(16'd0), .h_dm_ack(), .h_dm_q(),
    .h_push(1'b0), .h_push_t(2'd0), .h_push_d(16'd0), .h_push_ack(), .h_qfull(), .h_qempty(), .h_pop(1'b0), .h_out(oq), .h_outn(onn));
  integer n, N, i, fd; reg [1023:0] d;
  function [15:0] rx(input integer t); integer q; begin rx = 0; for (q = 0; q < 8; q = q + 1) rx = {rx[14:0], rx[15]} ^ c.rf[t*8+q]; end endfunction
  initial begin
    if (!$value$plusargs("dir=%s", d)) $finish; if (!$value$plusargs("n=%d", N)) N = 4000;
    $readmemh({d, "/im.hex"}, c.imem.m); $readmemh({d, "/stim.hex"}, stim);
    for (i = 0; i < 1024; i = i + 1) c.dmem.m[i] = 0;
    fd = $fopen({d, "/cfg.hex"}, "r"); i = $fscanf(fd, "%h %h %h", entry, mask, lown); $fclose(fd);
    fd = $fopen({d, "/rtl.txt"}, "w"); pins = 0;
    @(negedge clk); rst_n = 1;
    for (n = 0; n < N; n = n + 1) begin
      pins = stim[n]; start = (n == 0) ? 4'hF : 4'h0;
      @(posedge clk); #1;
      $fdisplay(fd, "%h %h %h %h %b %h %h %h %h %h %h %h %h %h %b %h", v, e, od, pc, run, rx(0), rx(1), rx(2), rx(3),
        {c.fz, c.fc}, {c.lc[3],c.lc[2],c.lc[1],c.lc[0]}, {c.cnt[3],c.cnt[2],c.cnt[1],c.cnt[0]}, {c.tp,c.ep,c.np,c.f_late,c.f_ovr,c.f_ill},
        {c.av, c.rv}, irq, onn);
      @(negedge clk);
    end
    $fclose(fd); $finish;
  end
endmodule
