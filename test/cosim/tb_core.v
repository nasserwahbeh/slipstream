// Lock-step trace of ss_core with random pins and random host activity, on IHP's own SRAM model.
// One stimulus word per clock: {pop, push, push_t, push_d, dm_req, dm_we, dm_a, dm_d, im_req, im_we, im_a, im_d, irqclr, stop, start, pins}
`timescale 1ns/1ps
module tb_core;
  reg clk = 0, rst_n = 0; always #5 clk = ~clk;
  reg [35:0] entry; reg [55:0] mask;
  reg [159:0] stim [0:65535]; reg [159:0] s;
  wire [12:0] pins = s[12:0]; wire [3:0] start = s[16:13], stop = s[20:17]; wire irqclr = s[21];
  wire [31:0] im_d = s[53:22]; wire [8:0] im_a = s[62:54]; wire im_we = s[63], im_req = s[64];
  wire [15:0] dm_d = s[80:65]; wire [9:0] dm_a = s[90:81]; wire dm_we = s[91], dm_req = s[92];
  wire [15:0] push_d = s[108:93]; wire [1:0] push_t = s[110:109]; wire push = s[111], pop = s[112];

  wire [13:0] v, e; wire [7:0] od; wire irq, im_ack, dm_ack, push_ack; wire [35:0] pc; wire [3:0] run, on, qfull, qempty;
  wire [17:0] oq; wire [31:0] im_q; wire [15:0] dm_q;
  ss_core c (.clk(clk), .rst_n(rst_n), .pin_i(pins), .pin_v(v), .pin_e(e), .pin_od(od), .irq(irq),
    .h_start(start), .h_stop(stop), .h_entry(entry), .h_mask(mask), .h_lown(4'd0), .h_irqclr(irqclr), .h_run(run), .h_pc(pc),
    .h_im_req(im_req), .h_im_we(im_we), .h_im_addr(im_a), .h_im_d(im_d), .h_im_ack(im_ack), .h_im_q(im_q),
    .h_dm_req(dm_req), .h_dm_we(dm_we), .h_dm_addr(dm_a), .h_dm_d(dm_d), .h_dm_ack(dm_ack), .h_dm_q(dm_q),
    .h_push(push), .h_push_t(push_t), .h_push_d(push_d), .h_push_ack(push_ack), .h_qfull(qfull), .h_qempty(qempty),
    .h_pop(pop), .h_out(oq), .h_outn(on), .h_alarm());

  integer n, clocks, i, fd; reg [1023:0] dir; reg ia, da, pa; reg [31:0] prog [0:511];
  // the eight registers of a thread, folded into one word
  function [15:0] regs(input integer t); integer r;
    begin regs = 0; for (r = 0; r < 8; r = r + 1) regs = {regs[14:0], regs[15]} ^ c.rf[t * 8 + r]; end
  endfunction
  initial begin
    if (!$value$plusargs("dir=%s", dir)) $finish;
    if (!$value$plusargs("n=%d", clocks)) clocks = 4000;
    $readmemh({dir, "/im.hex"}, prog); $readmemh({dir, "/stim.hex"}, stim);
    for (i = 0; i < 512; i = i + 1) c.imem.sram.i_SRAM_1P_behavioral_bm_bist.memory[i] = prog[i];
    for (i = 0; i < 1024; i = i + 1) c.dmem.sram.i_SRAM_1P_behavioral_bm_bist.memory[i] = 0;
    fd = $fopen({dir, "/cfg.hex"}, "r"); i = $fscanf(fd, "%h %h", entry, mask); $fclose(fd);
    fd = $fopen({dir, "/rtl.txt"}, "w"); s = 0;
    @(negedge clk); rst_n = 1;
    for (n = 0; n < clocks; n = n + 1) begin
      s = stim[n]; #1 ia = im_ack; da = dm_ack; pa = push_ack;
      @(posedge clk); #2;
      $fdisplay(fd, "%h %h %h %h %b %h %h %h %h %h %h %h %h %h %b %h %b%b%b %h%h%h%h %h %h", v, e, od, pc, run, regs(0), regs(1), regs(2), regs(3),
        {c.fz, c.fc}, {c.lc[3], c.lc[2], c.lc[1], c.lc[0]}, {c.cnt[3], c.cnt[2], c.cnt[1], c.cnt[0]},
        {c.tp, c.ep, c.np, c.f_late, c.f_ovr, c.f_ill}, {c.av, c.rv}, irq, on, ia, da, pa, c.qn[3], c.qn[2], c.qn[1], c.qn[0], im_q, dm_q);
      @(negedge clk);
    end
    for (i = 0; i < 1024; i = i + 1) $fdisplay(fd, "%h", c.dmem.sram.i_SRAM_1P_behavioral_bm_bist.memory[i]);
    $fclose(fd); $finish;
  end
endmodule
