// SPDX-License-Identifier: GPL-3.0-or-later
// SPDX-FileCopyrightText: 2026 IHP GmbH
//
// The echo of a one-bit link between two dies: one flip-flop on the clock that
// the other die forwards, which sends the received bit back. With INVERT high it
// sends the opposite bit, and the driver's STATUS has to go low. INVERT belongs
// to no clock, so it passes two flip-flops first.
//
// A one-lane version of CF_ECHO_core (vehicle/rtl/echo_core.v).
module LINK_ECHO_core #(
    parameter integer SG13G2_BONDPAD_RX = 0
) (
    input  wire d2d_fclk,
    input  wire d2d_frst_n,
    input  wire d2d_f,
    output wire d2d_r,
    input  wire invert
);
    wire payload_frst_n;
    wire payload_d2d_f;
    wire payload_invert;

    generate
        if (SG13G2_BONDPAD_RX == 1) begin : sg13g2_bondpad_rx
            // A real receiver gate first on each input pad's net; the clock has none.
            (* keep = 1 *) sg13g2_buf_8 rx_frst_n (.A(d2d_frst_n), .X(payload_frst_n));
            (* keep = 1 *) sg13g2_buf_8 rx_d2d_f  (.A(d2d_f),      .X(payload_d2d_f));
            (* keep = 1 *) sg13g2_buf_8 rx_invert (.A(invert),     .X(payload_invert));
        end else begin : generic_inputs
            assign payload_frst_n = d2d_frst_n;
            assign payload_d2d_f  = d2d_f;
            assign payload_invert = invert;
        end
    endgenerate

    reg [1:0] invert_q;
    always @(posedge d2d_fclk or negedge payload_frst_n)
        if (!payload_frst_n) invert_q <= 2'b00;
        else                 invert_q <= {invert_q[0], payload_invert};

    reg loop_q;
    always @(posedge d2d_fclk or negedge payload_frst_n)
        if (!payload_frst_n) loop_q <= 1'b0;
        else                 loop_q <= payload_d2d_f ^ invert_q[1];

    assign d2d_r = loop_q;
endmodule
