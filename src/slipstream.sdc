# Slipstream timing constraints. The defaults of LibreLane's base.sdc, with one change: the pad inputs are asynchronous.
# Every one of them, including the host SPI pins, goes through at least two flip-flops before use, and rst_n only
# reaches the two-flop reset synchroniser in project.v. So they have no setup or hold relation to clk.
create_clock -name clk -period $::env(CLOCK_PERIOD) [get_ports clk]
set_propagated_clock [get_clocks clk]
set_clock_uncertainty 0.25 [get_clocks clk]
set_clock_transition 0.15 [get_clocks clk]
set_timing_derate -early 0.95
set_timing_derate -late 1.05

set_false_path -from [get_ports {ui_in[*] uio_in[*] rst_n ena}]
set_output_delay [expr 0.2 * $::env(CLOCK_PERIOD)] -clock [get_clocks clk] [all_outputs]

set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin X [all_inputs]
set_load 0.006 [all_outputs]
set_max_fanout $::env(MAX_FANOUT_CONSTRAINT) [current_design]
if { [info exists ::env(MAX_TRANSITION_CONSTRAINT)] } { set_max_transition $::env(MAX_TRANSITION_CONSTRAINT) [current_design] }
if { [info exists ::env(MAX_CAPACITANCE_CONSTRAINT)] } { set_max_capacitance $::env(MAX_CAPACITANCE_CONSTRAINT) [current_design] }
