# The echo core alone, on the clock the driver forwards: assumed budgets, not a check of the link.
create_clock -name d2d_fclk -period 20.0 [get_ports d2d_fclk]
set_clock_uncertainty 0.25 [get_clocks d2d_fclk]
set_input_delay -clock [get_clocks d2d_fclk] -min 0.2 [get_ports {d2d_frst_n invert d2d_f}]
set_input_delay -clock [get_clocks d2d_fclk] -max 2.0 [get_ports {d2d_frst_n invert d2d_f}]
set_output_delay -clock [get_clocks d2d_fclk] -min -0.2 [get_ports d2d_r]
set_output_delay -clock [get_clocks d2d_fclk] -max 2.0 [get_ports d2d_r]
# What an output pad drives in the assembly: both pads (0.13 pF), the wires on both dies (0.1 pF) and the interposer's wire (at most 0.4 pF).
set_load 0.7 [get_ports d2d_r]
