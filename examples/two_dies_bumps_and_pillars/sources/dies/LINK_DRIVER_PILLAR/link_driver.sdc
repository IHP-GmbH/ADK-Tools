# The driver die alone: 20 ns clock, assumed arrival, output budgets and loads. The link is timed with both dies.
create_clock -name CLK -period 20.0 [get_ports CLK]
create_generated_clock -name d2d_fclk -source [get_ports CLK] -divide_by 1 [get_ports d2d_fclk]
set_clock_uncertainty 0.25 [get_clocks {CLK d2d_fclk}]
set_input_delay -clock [get_clocks CLK] -min 0.2 [get_ports {RSTN d2d_r}]
set_input_delay -clock [get_clocks CLK] -max 2.0 [get_ports {RSTN d2d_r}]
set_output_delay -clock [get_clocks CLK] -min -0.2 [get_ports {STATUS d2d_frst_n}]
set_output_delay -clock [get_clocks CLK] -max 2.0 [get_ports {STATUS d2d_frst_n}]
# The bit leaves on the falling edge and is read on the next rising edge of the forwarded clock.
set_output_delay -clock [get_clocks d2d_fclk] -min -0.2 [get_ports d2d_f]
set_output_delay -clock [get_clocks d2d_fclk] -max 2.0 [get_ports d2d_f]
# The far side of a link pad: its pad and wires (0.12 pF) and the interposer's wire (at most 0.4 pF).
set_load 0.55 [get_ports {STATUS d2d_fclk d2d_frst_n d2d_f}]
set_input_transition 0.1 [get_ports {CLK RSTN d2d_r}]
