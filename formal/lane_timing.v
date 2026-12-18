// Two lanes, same wire and configuration, different edits. Their timing must be identical for ever:
// what a program rewrites cannot change when anything leaves.
module lane_timing (input wire clk, input wire rst_n, input wire [15:0] pins, input wire [15:0] pinsn,
    input wire we, input wire [3:0] off, input wire [15:0] d, input wire we2, input wire [3:0] off2, input wire [15:0] d2, input wire [15:0] d1,
    input wire lput, input wire [7:0] ld, input wire lget);
  wire edit = (off >= 4'd10) && (off <= 4'd12);
  // copy a sees every write; copy b sees the same configuration but its own unrelated edits
  wire bw = (we && !edit) || (we2 && !(we && !edit) && off2 >= 4'd10 && off2 <= 4'd12);
  wire [3:0] bo = (we && !edit) ? off : off2; wire [15:0] bd = (we && !edit) ? d : d2;
  wire [399:0] fa, fb;
  wire aa, ba, ar, br, av, bv;
  ss_lane a (.clk(clk), .rst_n(rst_n), .pins(pins), .pinsn(pinsn), .cfg_we(we), .cfg_off(off), .cfg_d(d), .get_off(4'd0), .get_d(),
    .lput(lput), .lput_d(ld), .lput_rdy(ar), .lget(lget), .lget_d(), .lget_vld(av), .active_o(aa), .drv(), .opin(), .oval(), .apin(), .adrv(), .aval(), .f_t(fa));
  ss_lane b (.clk(clk), .rst_n(rst_n), .pins(pins), .pinsn(pinsn), .cfg_we(bw), .cfg_off(bo), .cfg_d(bd), .get_off(4'd0), .get_d(),
    .lput(lput), .lput_d(ld), .lput_rdy(br), .lget(lget), .lget_d(), .lget_vld(bv), .active_o(ba), .drv(), .opin(), .oval(), .apin(), .adrv(), .aval(), .f_t(fb));
  reg past = 0; always @(posedge clk) past <= 1; always @* if (!past) assume (!rst_n);
  always @* if (rst_n) begin
    same_out: assert (aa == ba && ar == br && av == bv);
    same_state: assert (fa == fb);
  end
  wire _u = &{1'b0, d1};
endmodule
