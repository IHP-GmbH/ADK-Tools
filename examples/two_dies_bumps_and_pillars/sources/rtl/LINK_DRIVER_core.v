// SPDX-License-Identifier: GPL-3.0-or-later
// SPDX-FileCopyrightText: 2026 IHP GmbH
//
// The driver of a one-bit link between two dies.
//
// It sends one pseudo-random bit per clock together with its clock and reset,
// and compares the bit that the other die registers and sends back with the bit
// it sent. STATUS is high while the last 127 bits, one whole period of the
// pattern, all came back right. One wrong bit pulls it low and the count starts
// again, so a link that is broken for good keeps STATUS low, never toggling.
//
// The bit leaves on the falling edge of the clock, half a period before the
// other die reads it on the rising edge of the forwarded clock.
//
// A one-lane version of CF_DRIVER_core (vehicle/rtl/driver_core.v).
module LINK_DRIVER_core #(
    parameter integer SG13G2_BONDPAD_RX = 0
) (
    input  wire clk,
    input  wire rst_n,       // asynchronous, active low
    output wire status,
    output wire d2d_fclk,    // forwarded clock
    output wire d2d_frst_n,  // forwarded reset
    output wire d2d_f,       // bit sent to the other die
    input  wire d2d_r        // bit that comes back
);
    wire payload_rst_n;
    wire payload_d2d_r;

    generate
        if (SG13G2_BONDPAD_RX == 1) begin : sg13g2_bondpad_rx
            // A real receiver gate first on each input pad's net.
            (* keep = 1 *) sg13g2_buf_8 rx_rst_n (.A(rst_n), .X(payload_rst_n));
            (* keep = 1 *) sg13g2_buf_8 rx_d2d_r (.A(d2d_r), .X(payload_d2d_r));
        end else begin : generic_inputs
            assign payload_rst_n = rst_n;
            assign payload_d2d_r = d2d_r;
        end
    endgenerate

    reg [6:0] lfsr;
    reg       launch_q;  // the bit on the wire, from the falling edge on
    reg       sent_q;    // the bit sent one clock earlier, beside the return
    reg [6:0] good_q;    // right bits in a row, stops at 127

    // x^7 + x^6 + 1, period 127, never all zero.
    always @(posedge clk or negedge payload_rst_n)
        if (!payload_rst_n) lfsr <= 7'h01;
        else                lfsr <= {lfsr[5:0], lfsr[6] ^ lfsr[5]};

    always @(negedge clk or negedge payload_rst_n)
        if (!payload_rst_n) launch_q <= 1'b0;
        else                launch_q <= lfsr[6];

    always @(posedge clk or negedge payload_rst_n)
        if (!payload_rst_n) begin
            sent_q <= 1'b0;
            good_q <= 7'd0;
        end else begin
            sent_q <= lfsr[6];
            if (payload_d2d_r != sent_q)  good_q <= 7'd0;
            else if (good_q != 7'd127)    good_q <= good_q + 7'd1;
        end

    generate
        if (SG13G2_BONDPAD_RX == 1) begin : sg13g2_clock_output
            // The flow repairs no load on a clock net, so the cell that drives
            // the pad, the interposer's wire and the other die is chosen here.
            (* keep = 1 *) sg13g2_buf_16 drv_d2d_fclk (.A(clk), .X(d2d_fclk));
        end else begin : generic_clock_output
            assign d2d_fclk = clk;
        end
    endgenerate

    assign d2d_frst_n = payload_rst_n;
    assign d2d_f      = launch_q;
    assign status     = (good_q == 7'd127);
endmodule
