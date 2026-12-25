// SPDX-License-Identifier: Apache-2.0
// Two lanes on the same wire with the same configuration and the same bytes to send. Their edits, releases and tap reads are unrelated.
// Everything that decides when something leaves must be equal in both for ever: what a program rewrites cannot change the timing.
module lane_timing (
    input wire clk, input wire rst_n, input wire [15:0] pins, input wire [15:0] pinsn,
    input wire cfg_we, input wire [3:0] cfg_off, input wire [15:0] cfg_d,                    // written to both, but never an edit
    input wire ea_we, input wire [3:0] ea_off, input wire [15:0] ea_d, input wire ea_get,    // edits and tap reads of copy a
    input wire eb_we, input wire [3:0] eb_off, input wire [15:0] eb_d, input wire eb_get,    // and of copy b
    input wire lput, input wire [7:0] lput_d
);
  function is_edit(input [3:0] o); is_edit = (o >= 4'd10) && (o <= 4'd12); endfunction       // EPOS, EDAT, FPOS
  wire both = cfg_we && !is_edit(cfg_off);
  wire [399:0] fa, fb;
  wire aa, ab, ra, rb;
  ss_lane a (.clk(clk), .rst_n(rst_n), .pins(pins), .pinsn(pinsn), .cfg_we(both || (ea_we && is_edit(ea_off))), .cfg_off(both ? cfg_off : ea_off),
    .cfg_d(both ? cfg_d : ea_d), .get_off(4'd0), .get_d(), .lput(lput), .lput_d(lput_d), .lput_rdy(ra), .lget(ea_get), .lget_d(), .lget_vld(),
    .active_o(aa), .alarm_o(), .drv(), .opin(), .oval(), .apin(), .adrv(), .aval(), .f_t(fa));
  ss_lane b (.clk(clk), .rst_n(rst_n), .pins(pins), .pinsn(pinsn), .cfg_we(both || (eb_we && is_edit(eb_off))), .cfg_off(both ? cfg_off : eb_off),
    .cfg_d(both ? cfg_d : eb_d), .get_off(4'd0), .get_d(), .lput(lput), .lput_d(lput_d), .lput_rdy(rb), .lget(eb_get), .lget_d(), .lget_vld(),
    .active_o(ab), .alarm_o(), .drv(), .opin(), .oval(), .apin(), .adrv(), .aval(), .f_t(fb));
  reg past = 1'b0; always @(posedge clk) past <= 1'b1;
  always @* if (!past) assume (!rst_n);
  always @* if (rst_n) begin
    same_out: assert (aa == ab && ra == rb);
    same_state: assert (fa == fb);
  end
endmodule
