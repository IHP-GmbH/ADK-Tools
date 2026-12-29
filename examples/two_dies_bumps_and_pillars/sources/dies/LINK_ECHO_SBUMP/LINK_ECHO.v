// SPDX-License-Identifier: GPL-3.0-or-later
// The echo die: bond pads around the hardened LINK_ECHO_core, no IO cells and no ESD protection.
module LINK_ECHO (
    input  wire d2d_fclk,
    input  wire d2d_frst_n,
    input  wire d2d_f,
    output wire d2d_r,
    input  wire INVERT,
    inout  wire VDD,
    inout  wire VSS
);
    LINK_ECHO_core u_core (
`ifdef USE_POWER_PINS
        .VDD(VDD), .VSS(VSS),
`endif
        .d2d_fclk(d2d_fclk),
        .d2d_frst_n(d2d_frst_n),
        .d2d_f(d2d_f),
        .d2d_r(d2d_r),
        .invert(INVERT)
    );
endmodule
