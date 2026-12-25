// SPDX-License-Identifier: Apache-2.0
// Slipstream core: four threads, one pipeline, strict rotation. See docs/SPEC.md sections 2 to 4.
//   thread t executes when ph == t. Then: +1 fetch address, +2 SRAM output to IR, +3 operand read.
`default_nettype none

module ss_core (
    input  wire         clk,
    input  wire         rst_n,
    input  wire [12:0]  pin_i,      // raw pad inputs
    output wire [13:0]  pin_v,
    output wire [13:0]  pin_e,
    output wire [7:0]   pin_od,
    output reg          irq,
    // host
    input  wire [3:0]   h_start,
    input  wire [3:0]   h_stop,
    input  wire [35:0]  h_entry,
    input  wire [55:0]  h_mask,
    input  wire [3:0]   h_lown,
    input  wire         h_irqclr,
    output wire [3:0]   h_run,
    output wire [35:0]  h_pc,
    input  wire         h_im_req,   // program memory access, held until h_im_ack
    input  wire         h_im_we,
    input  wire [8:0]   h_im_addr,
    input  wire [31:0]  h_im_d,
    output wire         h_im_ack,
    output wire [31:0]  h_im_q,     // valid the clock after ack
    input  wire         h_dm_req,
    input  wire         h_dm_we,
    input  wire [9:0]   h_dm_addr,
    input  wire [15:0]  h_dm_d,
    output wire         h_dm_ack,
    output wire [15:0]  h_dm_q,
    input  wire         h_push,     // held until h_push_ack
    input  wire [1:0]   h_push_t,
    input  wire [15:0]  h_push_d,
    output wire         h_push_ack,
    output wire [3:0]   h_qfull,
    output wire [3:0]   h_qempty,
    input  wire         h_pop,
    output wire [17:0]  h_out,
    output wire [3:0]   h_outn,
    output wire [1:0]   h_alarm     // per lane, one clock: a frame did not leave as promised
);
  // ------------------------------------------------- encodings, docs/SPEC.md section 4
  localparam [3:0] OP_PIN = 4'd0, OP_WAIT = 4'd1, OP_ILL = 4'd2, OP_ALU = 4'd3, OP_JMP = 4'd4, OP_JAL = 4'd5, OP_JR = 4'd6, OP_LD = 4'd7,
                   OP_ST = 4'd8, OP_PUSH = 4'd9, OP_POP = 4'd10, OP_LPUT = 4'd11, OP_LGET = 4'd12, OP_CFG = 4'd13, OP_GET = 4'd14, OP_MISC = 4'd15;
  localparam [2:0] A_NONE = 3'd0, A_LOW = 3'd1, A_HIGH = 3'd2, A_TOGGLE = 3'd3, A_OUT = 3'd4, A_OUTN = 3'd5, A_IN = 3'd6, A_RELEASE = 3'd7;
  localparam [1:0] ON_NEXT = 2'd0, ON_TICK = 2'd1, ON_E = 2'd2, ON_N = 2'd3;           // what an armed action waits for
  localparam [3:0] F_MOV = 4'd0, F_ADD = 4'd1, F_SUB = 4'd2, F_AND = 4'd3, F_OR = 4'd4, F_XOR = 4'd5, F_SHL = 4'd6, F_SHR = 4'd7,
                   F_CMP = 4'd8, F_CRC = 4'd9, F_RCL = 4'd10, F_RCR = 4'd11, F_SWAP = 4'd12, F_TST = 4'd13, F_ADC = 4'd14, F_REV = 4'd15;
  localparam [3:0] J_ALWAYS = 4'd0, J_Z = 4'd1, J_NZ = 4'd2, J_C = 4'd3, J_NC = 4'd4, J_HIGH = 4'd5, J_LOW = 4'd6, J_LOOP = 4'd7,
                   J_QUEUE = 4'd8, J_HOST = 4'd9, J_RX0 = 4'd10, J_RX1 = 4'd11, J_ACT0 = 4'd12, J_ACT1 = 4'd13, J_TX0 = 4'd14, J_TX1 = 4'd15;
  localparam [3:0] C_PERIOD = 4'd0, C_FRAC = 4'd1, C_PHASE = 4'd2, C_EVT = 4'd3, C_OD = 4'd4;
  localparam [3:0] G_NOW = 4'd0, G_FLAGS = 4'd1, G_ETIME = 4'd2, G_PINS = 4'd3, G_TID = 4'd4;
  localparam [3:0] M_HALT = 4'd1, M_TRST = 4'd2, M_IRQ = 4'd3, M_LC = 4'd4, M_CLR = 4'd5;
  integer ir, iw, it, iq;       // one loop variable per block
  genvar g;

  // ------------------------------------------------------------------ inputs
  reg [12:0] s1, s2, s3;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin s1 <= 0; s2 <= 0; s3 <= 0; end
    else begin s1 <= pin_i; s2 <= s1; s3 <= s2; end
  // second sample on the falling edge, for the lanes: half_i is the pad half a clock before s2
  reg [12:0] n1, n2, n3;
`ifdef SS_PROVE_CORE
  (* anyseq *) wire [12:0] n_any;                                                   // in the proof these samples are arbitrary
  always @(posedge clk or negedge rst_n) if (!rst_n) n1 <= 0; else n1 <= n_any;
`else
  always @(negedge clk or negedge rst_n) if (!rst_n) n1 <= 0; else n1 <= pin_i;
`endif
  always @(posedge clk or negedge rst_n) if (!rst_n) begin n2 <= 0; n3 <= 0; end else begin n2 <= n1; n3 <= n2; end
  wire [15:0] half_i = {3'b0, n3};
  wire [15:0] in16 = {3'b0, s2};
  wire [15:0] pv16 = {3'b0, s3};

  reg [15:0] now;
  reg [1:0]  ph;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin now <= 0; ph <= 0; end
    else begin now <= now + 16'd1; ph <= ph + 2'd1; end

  // ------------------------------------------------------------ thread state, one entry or bit per thread
  reg [15:0] rf [0:31];                              // r0-r7 of thread t at {t, n}
  reg [8:0]  pc [0:3];
  reg [7:0]  lc [0:3];                               // loop counter
  reg [15:0] wc [0:3];                               // slots spent in WAIT
  reg [3:0]  run, fz, fc, f_ill;                     // running, flags Z and C, illegal opcode met
  reg [3:0]  ldp;                                    // LD is in its second slot
  reg [3:0]  rv, rbit;                               // a sampled input bit that still has to go into its register

  // armed pin action: valid, what it waits for, pins and actions A and B, input pin and target register, phase load
  reg [3:0]  av, a_in, a_p, a_msb;
  reg [1:0]  a_sync [0:3];
  reg [3:0]  a_pa [0:3], a_pb [0:3], a_ip [0:3];
  reg [2:0]  a_oa [0:3], a_ob [0:3], a_r [0:3];

  // tick generator (cnt counts down, facc collects the fraction) and event detector
  reg [15:0] per [0:3], phs [0:3], cnt [0:3], etime [0:3];
  reg [7:0]  frac [0:3], facc [0:3];
  reg [6:0]  evt [0:3];
  reg [3:0]  tp, ep, np;                             // a tick, e edge or n edge that no action has used yet
  reg [3:0]  f_late, f_ovr;

  wire [3:0] tick, ee, ne, fire, use_t, use_e, use_n;

  // ---------------------------------------------------------------- pipeline
  wire [1:0] tf = ph - 2'd1;                 // thread fetching
  reg        v2, v3, xv;
  reg [31:0] ir3;                            // captured SRAM output
  reg [31:0] xi;
  reg [15:0] xa, xb, xc;
  wire [1:0] td = ph + 2'd1;                 // thread reading operands (executes next clock)
  wire [31:0] im_q;

  wire im_thr = run[tf];
  assign h_im_ack = h_im_req && !im_thr;
  assign h_im_q = im_q;

  ss_imem imem (.clk(clk), .en(im_thr || h_im_req), .we(!im_thr && h_im_we),
                .addr(im_thr ? pc[tf] : h_im_addr), .d(h_im_d), .q(im_q));

  wire [3:0] dop = ir3[31:28];
  wire [2:0] ia = (dop == OP_PIN) ? ir3[11:9] :
                  (dop == OP_CFG || dop == OP_MISC) ? ir3[21:19] : ir3[27:25];
  wire [2:0] ib = ir3[24:22];
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin v2 <= 0; v3 <= 0; xv <= 0; ir3 <= 0; xi <= 0; xa <= 0; xb <= 0; xc <= 0; end
    else begin
      v2 <= im_thr; v3 <= v2; xv <= v3;
      ir3 <= im_q;
      xi <= ir3;
      xa <= rf[{td, ia}]; xb <= rf[{td, ib}]; xc <= rf[{td, a_r[td]}];
    end

  // ---------------------------------------------------------------- execute
  wire [1:0]  t = ph;
  wire        vld = xv && run[t];
  wire [3:0]  op = xi[31:28];
  wire [15:0] imm = xi[15:0];
  wire op_pin = (op == OP_PIN), op_wait = (op == OP_WAIT), op_alu = (op == OP_ALU), op_jmp = (op == OP_JMP), op_ill = (op == OP_ILL);
  wire op_jal = (op == OP_JAL), op_jr = (op == OP_JR), op_ld = (op == OP_LD), op_st = (op == OP_ST);
  wire op_push = (op == OP_PUSH), op_pop = (op == OP_POP), op_lput = (op == OP_LPUT), op_lget = (op == OP_LGET);
  wire op_cfg = (op == OP_CFG), op_get = (op == OP_GET), op_misc = (op == OP_MISC);

  // input completion
  wire [15:0] inval = a_msb[t] ? {xc[14:0], rbit[t]} : {rbit[t], xc[15:1]};
  wire [15:0] pa = (rv[t] && a_r[t] == xi[11:9]) ? inval : xa;

  wire [2:0] actA = xi[21:19], actB = xi[14:12];
  wire outA = (actA == A_OUT || actA == A_OUTN), outB = (actB == A_OUT || actB == A_OUTN);
  wire inA = (actA == A_IN), inB = (actB == A_IN);
  wire pmsb = xi[8];
  wire obit = pmsb ? pa[15] : pa[0];
  wire pin_wr = (outA || outB) && xi[7];

  function [2:0] resolve(input [2:0] a, input d);          // data-dependent actions become fixed ones at issue
    case (a)
      A_OUT:  resolve = d ? A_HIGH : A_LOW;
      A_OUTN: resolve = d ? A_LOW : A_HIGH;
      A_IN:   resolve = A_NONE;
      default: resolve = a;
    endcase
  endfunction

  wire needs_arm = op_pin || op_wait || op_cfg || op_get || op_misc ||
                   (op_jmp && (xi[27:24] == J_HIGH || xi[27:24] == J_LOW));
  wire st_arm = av[t] && (a_in[t] || (!fire[t] && needs_arm));
  wire st_rv  = rv[t] && !(op_pin && !pin_wr);
  wire ex = vld && !st_arm && !st_rv;        // instruction may act in this slot

  // lanes
  wire [1:0] lown0 = h_lown[1:0], lown1 = h_lown[3:2];
  wire own0 = (lown0 == t), own1 = (lown1 == t);
  wire [5:0] cidx = xi[27:22], gidx = xi[24:19];
  wire [15:0] cfg_v = xi[17] ? imm : xa;
  wire cfg_go = ex && op_cfg;
  wire lcfg0 = cfg_go && cidx[5:4] == 2'd1 && own0;
  wire lcfg1 = cfg_go && cidx[5:4] == 2'd2 && own1;
  wire lsel = xi[21];
  wire lown_s = lsel ? own1 : own0;
  wire [1:0] lp_rdy, lg_v, l_act;
  wire [15:0] lg_d0, lg_d1, lq0, lq1;
  wire [1:0] l_drv, l_ov, l_adrv, l_av;
  wire [3:0] l_op0, l_op1, l_ap0, l_ap1;
  wire lput_ok = !lown_s || lp_rdy[lsel];
  wire lget_ok = !lown_s || lg_v[lsel];
  wire lput_go = ex && op_lput && lown_s;
  wire lget_go = ex && op_lget && lown_s;

  ss_lane lane0 (.clk(clk), .rst_n(rst_n), .pins(in16), .pinsn(half_i), .cfg_we(lcfg0), .cfg_off(cidx[3:0]), .cfg_d(cfg_v),
    .get_off(gidx[3:0]), .get_d(lq0), .lput(lput_go && !lsel), .lput_d(xb[7:0]), .lput_rdy(lp_rdy[0]),
    .lget(lget_go && !lsel), .lget_d(lg_d0), .lget_vld(lg_v[0]), .active_o(l_act[0]), .alarm_o(h_alarm[0]),
    .drv(l_drv[0]), .opin(l_op0), .oval(l_ov[0]), .apin(l_ap0), .adrv(l_adrv[0]), .aval(l_av[0]));
  ss_lane lane1 (.clk(clk), .rst_n(rst_n), .pins(in16), .pinsn(half_i), .cfg_we(lcfg1), .cfg_off(cidx[3:0]), .cfg_d(cfg_v),
    .get_off(gidx[3:0]), .get_d(lq1), .lput(lput_go && lsel), .lput_d(xb[7:0]), .lput_rdy(lp_rdy[1]),
    .lget(lget_go && lsel), .lget_d(lg_d1), .lget_vld(lg_v[1]), .active_o(l_act[1]), .alarm_o(h_alarm[1]),
    .drv(l_drv[1]), .opin(l_op1), .oval(l_ov[1]), .apin(l_ap1), .adrv(l_adrv[1]), .aval(l_av[1]));

  // queues: q holds four entries per thread (qw, qr, qn: write, read, count); oq holds eight {thread, word} for the host (ow, orp, on)
  reg [15:0] q [0:15];
  reg [1:0]  qw [0:3], qr [0:3];
  reg [2:0]  qn [0:3];
  wire [3:0] qfull = {qn[3] == 3'd4, qn[2] == 3'd4, qn[1] == 3'd4, qn[0] == 3'd4};
  wire [3:0] qemp  = {qn[3] == 3'd0, qn[2] == 3'd0, qn[1] == 3'd0, qn[0] == 3'd0};
  assign h_qfull = qfull; assign h_qempty = qemp;
  reg [17:0] oq [0:7];
  reg [2:0]  ow, orp;
  reg [3:0]  on;
  wire ofull = (on == 4'd8);
  assign h_out = oq[orp]; assign h_outn = on;

  wire [2:0] pdst = xi[21:19];
  wire push_ok = pdst[2] ? !ofull : !qfull[pdst[1:0]];
  wire push_q = ex && op_push && !pdst[2] && push_ok;
  wire push_o = ex && op_push && pdst[2] && push_ok;
  wire pop_q  = ex && op_pop && !qemp[t];
  assign h_push_ack = h_push && !push_q;      // dropped when full: the host checks first
  wire hpush_go = h_push_ack && !qfull[h_push_t];

  // ALU
  wire [3:0] f = xi[21:18];
  wire [15:0] bb = xi[17] ? imm : xb;
  wire is_sub = (f == F_SUB || f == F_CMP);
  wire [16:0] sum = {1'b0, xa} + {1'b0, is_sub ? ~bb : bb} +
                    {16'b0, is_sub || (f == F_ADC && fc[t])};
  reg [15:0] ar; reg ac;
  always @* begin
    ar = bb; ac = fc[t];
    case (f)
      F_MOV:  ar = bb;
      F_ADD, F_SUB, F_CMP, F_ADC: begin ar = sum[15:0]; ac = sum[16]; end
      F_AND, F_TST: ar = xa & bb;
      F_OR:   ar = xa | bb;
      F_XOR:  ar = xa ^ bb;
      F_SHL:  ar = xa << bb[3:0];
      F_SHR:  ar = xa >> bb[3:0];
      F_CRC:  ar = {xa[14:0], 1'b0} ^ ((xa[15] ^ fc[t]) ? bb : 16'd0);
      F_RCL:  begin ar = {xa[14:0], fc[t]}; ac = xa[15]; end
      F_RCR:  begin ar = {fc[t], xa[15:1]}; ac = xa[0]; end
      F_SWAP: ar = {bb[7:0], bb[15:8]};
      F_REV:  for (ir = 0; ir < 16; ir = ir + 1) ar[ir] = bb[15 - ir];
    endcase
  end
  wire alu_wr = (f != F_CMP && f != F_TST);

  // data memory
  wire [9:0] dm_a = xb[9:0] + imm[9:0];
  wire ld_go = ex && op_ld && !ldp[t];
  wire st_go = ex && op_st;
  wire dm_thr = ld_go || st_go;
  wire [15:0] dm_q;
  reg  [15:0] dq1, dq2, dq3;
  assign h_dm_ack = h_dm_req && !dm_thr;
  assign h_dm_q = dm_q;
  ss_dmem dmem (.clk(clk), .en(dm_thr || h_dm_req), .we(dm_thr ? st_go : h_dm_we),
                .addr(dm_thr ? dm_a : h_dm_addr), .d(dm_thr ? xa : h_dm_d), .q(dm_q));
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin dq1 <= 0; dq2 <= 0; dq3 <= 0; end
    else begin dq1 <= dm_q; dq2 <= dq1; dq3 <= dq2; end

  // GET
  reg [15:0] gq;
  always @* begin
    gq = 16'd0;
    if (gidx[5:4] == 2'd1) gq = own0 ? lq0 : 16'd0;
    else if (gidx[5:4] == 2'd2) gq = own1 ? lq1 : 16'd0;
    else if (gidx[5:4] == 2'd0) case (gidx[3:0])
      G_NOW:   gq = now;
      G_FLAGS: gq = {13'b0, f_ill[t], f_ovr[t], f_late[t]};
      G_ETIME: gq = etime[t];
      G_PINS:  gq = in16;
      G_TID:   gq = {14'b0, t};
      default: gq = 16'd0;
    endcase
  end

  // WAIT
  wire w_hit = (in16[xi[25:22]] == xi[21]);
  wire w_out = xi[20] && (wc[t] == imm);

  // branch
  wire [7:0] lcm = lc[t] - 8'd1;
  wire lcnz = (lcm != 8'd0);
  reg cond;
  always @* case (xi[27:24])
    J_ALWAYS: cond = 1'b1;
    J_Z:      cond = fz[t];
    J_NZ:     cond = !fz[t];
    J_C:      cond = fc[t];
    J_NC:     cond = !fc[t];
    J_HIGH:   cond = in16[xi[19:16]];
    J_LOW:    cond = !in16[xi[19:16]];
    J_LOOP:   cond = lcnz;
    J_QUEUE:  cond = !qemp[t];
    J_HOST:   cond = !ofull;
    J_RX0:    cond = own0 && lg_v[0];
    J_RX1:    cond = own1 && lg_v[1];
    J_ACT0:   cond = own0 && l_act[0];
    J_ACT1:   cond = own1 && l_act[1];
    J_TX0:    cond = own0 && lp_rdy[0];
    J_TX1:    cond = own1 && lp_rdy[1];
  endcase

  // completion of the instruction in this slot
  reg done;
  always @* begin
    done = ex;
    case (op)
      OP_WAIT: done = ex && (w_hit || w_out);
      OP_LD:   done = ex && ldp[t];
      OP_PUSH: done = ex && push_ok;
      OP_POP:  done = ex && !qemp[t];
      OP_LPUT: done = ex && lput_ok;
      OP_LGET: done = ex && lget_ok;
      default: done = ex;
    endcase
  end

  wire [3:0] sub = xi[27:24];
  wire misc = ex && op_misc;
  wire halt = (misc && sub == M_HALT) || (ex && op_ill);

  // register write
  reg        we; reg [2:0] wa; reg [15:0] wd;
  always @* begin
    we = 1'b0; wa = xi[27:25]; wd = ar;
    if (vld && rv[t]) begin we = 1'b1; wa = a_r[t]; wd = inval; end
    else if (done) case (op)
      OP_PIN:  begin we = pin_wr; wa = xi[11:9]; wd = pmsb ? {xa[14:0], 1'b0} : {1'b0, xa[15:1]}; end
      OP_ALU:  we = alu_wr;
      OP_JAL:  begin we = 1'b1; wd = {7'b0, pc[t] + 9'd1}; end
      OP_LD:   begin we = 1'b1; wd = dq3; end
      OP_POP:  begin we = 1'b1; wd = q[{t, qr[t]}]; end
      OP_LGET: begin we = 1'b1; wd = lown_s ? (lsel ? lg_d1 : lg_d0) : 16'h8000; end
      OP_GET:  begin we = 1'b1; wd = gq; end
      default: ;
    endcase
  end
  always @(posedge clk or negedge rst_n)
    if (!rst_n) for (iw = 0; iw < 32; iw = iw + 1) rf[iw] <= 16'd0;
    else if (we) rf[{t, wa}] <= wd;

  wire iss = ex && op_pin;
  wire [8:0] pcn = (op_jmp && cond) ? xi[8:0] : op_jal ? xi[8:0] : op_jr ? xb[8:0] :
                   (op_pin && xi[5] && lcnz) ? pc[t] - {6'b0, xi[4:2]} : pc[t] + 9'd1;

  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      run <= 0; fz <= 0; fc <= 0; ldp <= 0; f_ill <= 0; irq <= 0;
      for (it = 0; it < 4; it = it + 1) begin pc[it] <= 0; lc[it] <= 0; wc[it] <= 0; end
    end else begin
      if (h_irqclr) irq <= 1'b0;
      if (misc && sub == M_IRQ) irq <= 1'b1;
      if (vld && rv[t]) fc[t] <= rbit[t];
      if (ex) begin
        if (op_ld) ldp[t] <= !ldp[t];
        if (op_wait) begin
          wc[t] <= done ? 16'd0 : wc[t] + 16'd1;
          if (done) fz[t] <= !w_hit;
        end
        if (op_alu) begin fz[t] <= (ar == 16'd0); fc[t] <= ac; end
        if (op_pin && (outA || outB)) fc[t] <= obit;
        if ((op_pin && xi[5]) || (op_jmp && xi[27:24] == J_LOOP)) lc[t] <= lcm;
        if (op_misc && sub == M_LC) lc[t] <= cfg_v[7:0];
        if (op_misc && sub == M_CLR) f_ill[t] <= 1'b0;
        if (op_ill) f_ill[t] <= 1'b1;
        if (halt) run[t] <= 1'b0;
        else if (done) pc[t] <= pcn;
      end
      for (it = 0; it < 4; it = it + 1) begin
        if (h_stop[it]) run[it] <= 1'b0;
        if (h_start[it]) begin
          run[it] <= 1'b1; pc[it] <= h_entry[9*it +: 9]; ldp[it] <= 0; wc[it] <= 0; lc[it] <= 0;
          fz[it] <= 0; fc[it] <= 0; f_ill[it] <= 0;
        end
      end
    end
  assign h_run = run;
  assign h_pc = {pc[3], pc[2], pc[1], pc[0]};

  // ---------------------------------------------------------- armed, tick, event
  generate for (g = 0; g < 4; g = g + 1) begin : th
    wire me = (t == g[1:0]);
    wire cw = cfg_go && me && cidx[5:4] == 2'd0;
    wire trst = misc && me && sub == M_TRST;
    wire clrf = misc && me && sub == M_CLR;
    wire epn = in16[evt[g][3:0]], epv = pv16[evt[g][3:0]];
    wire rise = epn && !epv, fall = !epn && epv;
    assign ee[g] = evt[g][4] ? fall : rise;
    assign ne[g] = evt[g][4] ? rise : fall;
    assign tick[g] = (per[g] != 16'd0) && (cnt[g] == 16'd0);
    assign fire[g] = av[g] && (a_sync[g] == ON_NEXT ||
                               (a_sync[g] == ON_TICK && (tick[g] || tp[g])) ||
                               (a_sync[g] == ON_E && (ee[g] || ep[g])) ||
                               (a_sync[g] == ON_N && (ne[g] || np[g])));
    assign use_t[g] = fire[g] && a_sync[g] == ON_TICK;
    assign use_e[g] = fire[g] && a_sync[g] == ON_E;
    assign use_n[g] = fire[g] && a_sync[g] == ON_N;
    wire ploadc = trst || (cw && cidx[3:0] == C_PERIOD) || (fire[g] && a_p[g]);
    wire pload = ploadc || (evt[g][5] && (ee[g] || (evt[g][6] && ne[g])));
    wire [8:0] fs = {1'b0, facc[g]} + {1'b0, frac[g]};

    always @(posedge clk or negedge rst_n)
      if (!rst_n) begin
        per[g] <= 0; frac[g] <= 0; phs[g] <= 0; evt[g] <= 0; cnt[g] <= 0; facc[g] <= 0;
        tp[g] <= 0; ep[g] <= 0; np[g] <= 0; f_late[g] <= 0; f_ovr[g] <= 0; etime[g] <= 0;
        av[g] <= 0; a_in[g] <= 0; a_p[g] <= 0; a_msb[g] <= 0; a_sync[g] <= 0;
        a_pa[g] <= 0; a_pb[g] <= 0; a_ip[g] <= 0; a_oa[g] <= 0; a_ob[g] <= 0; a_r[g] <= 0;
        rv[g] <= 0; rbit[g] <= 0;
      end else begin
        if (cw) case (cidx[3:0])
          C_PERIOD: per[g] <= cfg_v;
          C_FRAC:   frac[g] <= cfg_v[7:0];
          C_PHASE:  phs[g] <= cfg_v;
          C_EVT:    evt[g] <= cfg_v[6:0];
          default: ;
        endcase
        if (pload) begin cnt[g] <= (phs[g] == 16'd0) ? 16'd0 : phs[g] - 16'd1; facc[g] <= 8'd0; end
        else if (tick[g]) begin cnt[g] <= per[g] - 16'd1 + {15'b0, fs[8]}; facc[g] <= fs[7:0]; end
        else if (per[g] != 16'd0) cnt[g] <= cnt[g] - 16'd1;

        tp[g] <= ((tp[g] || tick[g]) && !use_t[g]) || (tp[g] && tick[g]);
        ep[g] <= ((ep[g] || ee[g]) && !use_e[g]) || (ep[g] && ee[g]);
        np[g] <= ((np[g] || ne[g]) && !use_n[g]) || (np[g] && ne[g]);
        if (ploadc) tp[g] <= 1'b0;
        if ((cw && cidx[3:0] == C_EVT) || clrf) begin ep[g] <= 1'b0; np[g] <= 1'b0; end
        if (clrf) tp[g] <= 1'b0;
        if (ee[g] || ne[g]) etime[g] <= now;

        if (use_t[g] && tp[g]) f_late[g] <= 1'b1;
        if ((ee[g] && ep[g] && !use_e[g]) || (ne[g] && np[g] && !use_n[g])) f_ovr[g] <= 1'b1;
        if (clrf) begin f_late[g] <= 1'b0; f_ovr[g] <= 1'b0; end

        if (vld && me && rv[g]) rv[g] <= 1'b0;
        if (fire[g]) begin
          av[g] <= 1'b0;
          if (a_in[g]) begin rv[g] <= 1'b1; rbit[g] <= in16[a_ip[g]]; end
        end
        if (iss && me) begin
          av[g] <= 1'b1; a_sync[g] <= xi[27:26]; a_p[g] <= xi[6];
          a_pa[g] <= xi[25:22]; a_oa[g] <= resolve(actA, obit);
          a_pb[g] <= xi[18:15]; a_ob[g] <= resolve(actB, obit);
          a_in[g] <= inA || inB; a_ip[g] <= inA ? xi[25:22] : xi[18:15];
          if (inA || inB) begin a_r[g] <= xi[11:9]; a_msb[g] <= pmsb; end
        end
        if (h_stop[g]) av[g] <= 1'b0;             // a stopped thread moves no pin afterwards
        if (h_start[g]) begin
          av[g] <= 0; rv[g] <= 0; tp[g] <= 0; ep[g] <= 0; np[g] <= 0; f_late[g] <= 0; f_ovr[g] <= 0;
          per[g] <= 0; frac[g] <= 0; phs[g] <= 0; evt[g] <= 0;
        end
      end
  end endgenerate

  // --------------------------------------------------------------- output pins
  reg [15:0] o_v, o_e;
  reg [7:0]  od;
  reg [15:0] v_next, e_next;
  integer k;
  wire [63:0] mk16 = {2'b0, h_mask[55:42], 2'b0, h_mask[41:28], 2'b0, h_mask[27:14], 2'b0, h_mask[13:0]};
  always @* begin
    v_next = o_v; e_next = o_e;
    for (k = 3; k >= 0; k = k - 1) if (fire[k]) begin
      if (a_oa[k] != A_NONE && mk16[16*k + {28'd0, a_pa[k]}]) begin
        case (a_oa[k])
          A_LOW:    v_next[a_pa[k]] = 1'b0;
          A_HIGH:   v_next[a_pa[k]] = 1'b1;
          A_TOGGLE: v_next[a_pa[k]] = ~o_v[a_pa[k]];
          default: ;
        endcase
        e_next[a_pa[k]] = (a_oa[k] != A_RELEASE);
      end
      if (a_ob[k] != A_NONE && mk16[16*k + {28'd0, a_pb[k]}]) begin
        case (a_ob[k])
          A_LOW:    v_next[a_pb[k]] = 1'b0;
          A_HIGH:   v_next[a_pb[k]] = 1'b1;
          A_TOGGLE: v_next[a_pb[k]] = ~o_v[a_pb[k]];
          default: ;
        endcase
        e_next[a_pb[k]] = (a_ob[k] != A_RELEASE);
      end
    end
  end
  wire [7:0] mk8 = h_mask[14*t +: 8];
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin o_v <= 0; o_e <= 0; od <= 0; end
    else begin
      o_v <= v_next; o_e <= e_next;
      if (cfg_go && cidx == {2'd0, C_OD}) od <= (od & ~mk8) | (cfg_v[7:0] & mk8);
    end

  // lanes take over the pins they drive, if their owner may use them
  wire [15:0] lm0 = {2'b0, h_mask[14*lown0 +: 14]}, lm1 = {2'b0, h_mask[14*lown1 +: 14]};
  reg [15:0] pv, pe;
  always @* begin
    pv = o_v; pe = o_e;
    if (l_drv[1]  && lm1[l_op1]) begin pv[l_op1] = l_ov[1]; pe[l_op1] = 1'b1; end
    if (l_adrv[1] && lm1[l_ap1]) begin pv[l_ap1] = l_av[1]; pe[l_ap1] = 1'b1; end
    if (l_drv[0]  && lm0[l_op0]) begin pv[l_op0] = l_ov[0]; pe[l_op0] = 1'b1; end
    if (l_adrv[0] && lm0[l_ap0]) begin pv[l_ap0] = l_av[0]; pe[l_ap0] = 1'b1; end
  end
  // final register: one clock later, glitch free
  reg [13:0] fv, fe;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin fv <= 0; fe <= 0; end
    else begin fv <= pv[13:0] & ~{6'd0, od}; fe <= pe[13:0] & ~{6'd0, od & pv[7:0]}; end   // open drain: low or not driven
  assign pin_v = fv; assign pin_e = fe; assign pin_od = od;

  // ------------------------------------------------------------------- queues
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      for (iq = 0; iq < 16; iq = iq + 1) q[iq] <= 0;
      for (iq = 0; iq < 4; iq = iq + 1) begin qw[iq] <= 0; qr[iq] <= 0; qn[iq] <= 0; end
      for (iq = 0; iq < 8; iq = iq + 1) oq[iq] <= 0;
      ow <= 0; orp <= 0; on <= 0;
    end else begin
      if (push_q) begin q[{pdst[1:0], qw[pdst[1:0]]}] <= xb; qw[pdst[1:0]] <= qw[pdst[1:0]] + 2'd1; end
      else if (hpush_go) begin q[{h_push_t, qw[h_push_t]}] <= h_push_d; qw[h_push_t] <= qw[h_push_t] + 2'd1; end
      if (pop_q) qr[t] <= qr[t] + 2'd1;
      for (iq = 0; iq < 4; iq = iq + 1)
        qn[iq] <= qn[iq] + {2'b0, (push_q && pdst[1:0] == iq[1:0]) || (hpush_go && h_push_t == iq[1:0])}
                       - {2'b0, pop_q && t == iq[1:0]};
      if (push_o) begin oq[ow] <= {t, xb}; ow <= ow + 3'd1; end
      if (h_pop && on != 4'd0) orp <= orp + 3'd1;
      on <= on + {3'b0, push_o} - {3'b0, h_pop && on != 4'd0};
    end

  wire _unused = &{1'b0, pa[14:1], in16[15:13], pv16[15:13], pv[15:14], pe[15:14], o_v[15:14], lm0[15:14], lm1[15:14]};

`ifdef SS_PROVE_CORE
  // ---- thread separation, for any program and any memory contents
  reg past = 1'b0; always @(posedge clk) past <= 1'b1;
  always @* if (!past) assume (!rst_n);
  reg [1:0] p_ph; reg p_ok; reg [15:0] p_v, p_e; reg [3:0] p_start, p_stop;
  (* anyconst *) reg [1:0] ft; (* anyconst *) reg [2:0] fr; (* anyconst *) reg [3:0] fp;
  reg [15:0] p_r; reg [8:0] p_pc; reg [7:0] p_lc; reg p_z, p_c;
  always @(posedge clk) begin
    p_ok <= rst_n; p_ph <= ph; p_v <= o_v; p_e <= o_e; p_start <= h_start; p_stop <= h_stop;
    p_r <= rf[{ft, fr}]; p_pc <= pc[ft]; p_lc <= lc[ft]; p_z <= fz[ft]; p_c <= fc[ft];
  end
  // The pads, one clock later: lane 0 before lane 1 before the pin register, a lane only where its owner's mask allows, then open drain.
  wire [15:0] fm0 = {2'b0, h_mask[14 * lown0 +: 14]}, fm1 = {2'b0, h_mask[14 * lown1 +: 14]}, fmt = {2'b0, h_mask[14 * t +: 14]};
  wire out0 = fm0[fp] && l_drv[0] && l_op0 == fp, aux0 = fm0[fp] && l_adrv[0] && l_ap0 == fp;
  wire out1 = fm1[fp] && l_drv[1] && l_op1 == fp, aux1 = fm1[fp] && l_adrv[1] && l_ap1 == fp;
  wire src_v = aux0 ? l_av[0] : out0 ? l_ov[0] : aux1 ? l_av[1] : out1 ? l_ov[1] : o_v[fp];
  wire src_e = aux0 || out0 || aux1 || out1 || o_e[fp];
  wire od_fp = !fp[3] && od[fp[2:0]];
  reg p_srcv, p_srce, p_odw, p_od;
  always @(posedge clk) begin p_srcv <= src_v; p_srce <= src_e; p_odw <= cfg_go && cidx == 6'd4 && fmt[fp]; p_od <= od_fp; end
  // does a thread that may use pin fp name it in the action it fires?
  integer fk; reg named, p_named;
  always @* begin
    named = 1'b0;
    for (fk = 0; fk < 4; fk = fk + 1)
      if (fire[fk] && fp < 4'd14 && h_mask[14 * fk + {28'd0, fp}]
          && ((a_oa[fk] != A_NONE && a_pa[fk] == fp) || (a_ob[fk] != A_NONE && a_pb[fk] == fp))) named = 1'b1;
  end
  always @(posedge clk) p_named <= named;
  // only its owner configures a lane, gives it bytes and takes its tap entries
  always @* if (rst_n) begin
    if (lown0 != t) owner0: assert (!lcfg0 && !(lput_go && !lsel) && !(lget_go && !lsel));
    if (lown1 != t) owner1: assert (!lcfg1 && !(lput_go && lsel) && !(lget_go && lsel));
  end
  always @* if (past && p_ok && rst_n) begin
    rotate: assert (ph == p_ph + 2'd1);
    if (p_ph != ft && !p_start[ft])                             // only its own slot changes a thread's state
      own: assert (rf[{ft, fr}] == p_r && pc[ft] == p_pc && lc[ft] == p_lc && fz[ft] == p_z && fc[ft] == p_c);
    if (!p_named) fence: assert (o_v[fp] == p_v[fp] && o_e[fp] == p_e[fp]);
    if (!p_odw) drain: assert (od_fp == p_od);
    if (fp < 4'd14) pad: assert (fv[fp] == (p_srcv && !p_od) && fe[fp] == (p_srce && !(p_od && p_srcv)));
  end
`endif
endmodule
