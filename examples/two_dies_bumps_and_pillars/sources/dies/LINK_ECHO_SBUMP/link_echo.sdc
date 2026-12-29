# The echo die alone, on the clock the driver forwards: assumed arrival, output budgets and loads. The link is timed with both dies.
create_clock -name d2d_fclk -period 20.0 [get_ports d2d_fclk]
set_clock_uncertainty 0.25 [get_clocks d2d_fclk]
set_input_delay -clock [get_clocks d2d_fclk] -min 0.2 [get_ports {d2d_frst_n INVERT d2d_f}]
set_input_delay -clock [get_clocks d2d_fclk] -max 2.0 [get_ports {d2d_frst_n INVERT d2d_f}]
set_output_delay -clock [get_clocks d2d_fclk] -min -0.2 [get_ports d2d_r]
set_output_delay -clock [get_clocks d2d_fclk] -max 2.0 [get_ports d2d_r]
# The far side of a link pad: its pad and wires (0.12 pF) and the interposer's wire (at most 0.4 pF).
set_load 0.55 [get_ports d2d_r]
set_input_transition 0.1 [get_ports {d2d_fclk d2d_frst_n INVERT d2d_f}]
