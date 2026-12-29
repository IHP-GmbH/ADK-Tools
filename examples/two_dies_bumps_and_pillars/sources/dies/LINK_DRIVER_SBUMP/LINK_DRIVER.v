// SPDX-License-Identifier: GPL-3.0-or-later
// The driver die: bond pads around the hardened LINK_DRIVER_core, no IO cells and no ESD protection.
module LINK_DRIVER (
    input  wire CLK,
    input  wire RSTN,
    output wire STATUS,
    output wire d2d_fclk,
    output wire d2d_frst_n,
    output wire d2d_f,
    input  wire d2d_r,
    inout  wire VDD,
    inout  wire VSS
);
    LINK_DRIVER_core u_core (
`ifdef USE_POWER_PINS
        .VDD(VDD), .VSS(VSS),
`endif
        .clk(CLK),
        .rst_n(RSTN),
        .status(STATUS),
        .d2d_fclk(d2d_fclk),
        .d2d_frst_n(d2d_frst_n),
        .d2d_f(d2d_f),
        .d2d_r(d2d_r)
    );
endmodule
