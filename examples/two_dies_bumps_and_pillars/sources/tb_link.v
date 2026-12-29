// SPDX-License-Identifier: GPL-3.0-or-later
// Both cores joined by four wires with a delay each; one wire can be broken.
`timescale 1ns/1ps
module tb_link;
    reg clk = 0, rst_n = 0, invert = 0;
    always #10 clk = ~clk;             // 50 MHz

    integer fault_net = 0;             // 0 none, 1 clock, 2 reset, 3 data out, 4 data back
    integer fault_val = 0;             // the level a broken net is stuck at
    integer do_invert = 0;
    real    wire_ns = 0.1;
    integer high = 0, low = 0, rises = 0, falls = 0, first = -1, n = 0;
    integer live_f = 0, live_r = 0;

    wire status, fclk_a, frst_a, f_a, r_b;
    reg  fclk_b, frst_b, f_b, r_a;
    always @(fclk_a) fclk_b <= #(wire_ns) fclk_a;
    always @(frst_a) frst_b <= #(wire_ns) frst_a;
    always @(f_a)    f_b    <= #(wire_ns) f_a;
    always @(r_b)    r_a    <= #(wire_ns) r_b;
    wire v = (fault_val != 0);
    wire fclk_x = (fault_net == 1) ? v : fclk_b;
    wire frst_x = (fault_net == 2) ? v : frst_b;
    wire f_x    = (fault_net == 3) ? v : f_b;
    wire r_x    = (fault_net == 4) ? v : r_a;

    LINK_DRIVER_core u1 (.clk(clk), .rst_n(rst_n), .status(status), .d2d_fclk(fclk_a),
                         .d2d_frst_n(frst_a), .d2d_f(f_a), .d2d_r(r_x));
    LINK_ECHO_core   u2 (.d2d_fclk(fclk_x), .d2d_frst_n(frst_x), .d2d_f(f_x), .d2d_r(r_b),
                         .invert(invert));

    always @(f_a) if (rst_n) live_f = live_f + 1;
    always @(r_b) if (rst_n) live_r = live_r + 1;
    always @(posedge status) if (rst_n) rises = rises + 1;
    always @(negedge status) if (rst_n) falls = falls + 1;
    always @(negedge clk) if (rst_n) begin
        n = n + 1;
        if (status === 1'b1) begin high = high + 1; if (first < 0) first = n; end
        else low = low + 1;
    end
    initial begin
        if ($value$plusargs("net=%d", fault_net)) ;
        if ($value$plusargs("val=%d", fault_val)) ;
        if ($value$plusargs("invert=%d", do_invert)) ;
        if ($value$plusargs("wire=%f", wire_ns)) ;
        invert = (do_invert == 1);
        #95 rst_n = 1;
        repeat (1000) @(posedge clk);
        if (do_invert == 2) begin invert = 1; repeat (1000) @(posedge clk); end
        #1 $display("net=%0d val=%0d invert=%0d wire=%0.2f clocks=%0d high=%0d low=%0d first=%0d rises=%0d falls=%0d last=%b f_edges=%0d r_edges=%0d",
            fault_net, fault_val, do_invert, wire_ns, n, high, low, first, rises, falls, status, live_f, live_r);
        $finish;
    end
endmodule
