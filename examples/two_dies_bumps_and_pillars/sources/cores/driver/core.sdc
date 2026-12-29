# The driver core alone: 20 ns clock, assumed arrival and output budgets, not a check of the link.
create_clock -name clk -period 20.0 [get_ports clk]
create_generated_clock -name d2d_fclk -source [get_ports clk] -divide_by 1 [get_ports d2d_fclk]
set_clock_uncertainty 0.25 [get_clocks {clk d2d_fclk}]
set_input_delay -clock [get_clocks clk] -min 0.2 [get_ports {rst_n d2d_r}]
set_input_delay -clock [get_clocks clk] -max 2.0 [get_ports {rst_n d2d_r}]
set_output_delay -clock [get_clocks clk] -min -0.2 [get_ports {status d2d_frst_n}]
set_output_delay -clock [get_clocks clk] -max 2.0 [get_ports {status d2d_frst_n}]
# The bit leaves on the falling edge and is read on the next rising edge of the forwarded clock.
set_output_delay -clock [get_clocks d2d_fclk] -min -0.2 [get_ports d2d_f]
set_output_delay -clock [get_clocks d2d_fclk] -max 2.0 [get_ports d2d_f]
# What an output pad drives in the assembly: both pads (0.13 pF), the wires on both dies (0.1 pF) and the interposer's wire (at most 0.4 pF).
set_load 0.7 [get_ports {status d2d_fclk d2d_frst_n d2d_f}]
