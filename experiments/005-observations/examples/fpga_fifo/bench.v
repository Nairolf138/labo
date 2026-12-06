`timescale 1ns/1ps
module bench;
    parameter DEPTH = 16;
    parameter WIDTH = 8;
    reg clk = 0, reset = 1, wr = 0, rd = 0;
    reg [WIDTH-1:0] data = 0;
    wire full, empty;
    wire [$clog2(DEPTH):0] level;
    wire [WIDTH-1:0] head;
    fifo_io #(.DEPTH(DEPTH), .WIDTH(WIDTH)) dut(clk, reset, wr, rd, data, full, empty, level, head);

    reg [WIDTH-1:0] shadow [0:DEPTH-1];
    integer used = 0, cycles = 0, pushes = 0, pops = 0;
    integer i, saved, ordinary;
    reg accepted_write, accepted_read;
    reg [31:0] rng = 32'h487eca10;
    reg trace = 0, headroom = 0;

    task initialize;
        begin
            reset = 1;
            wr = 0;
            rd = 0;
            #5 clk = 1;
            #5 clk = 0;
            reset = 0;
            used = 0;
        end
    endtask

    task step(input write_request, input read_request, input [WIDTH-1:0] payload);
        integer old, index;
        begin
            wr = write_request;
            rd = read_request;
            data = payload;
            #5;
            if (level !== used || empty !== (used == 0))
                $fatal(1, "invalid pre-edge level or empty at cycle %0d", cycles);
            old = used;
            accepted_read = rd && !empty;
            accepted_write = wr && !full;
            if (used > 0 && head !== shadow[0])
                $fatal(1, "unexpected head at cycle %0d: expected %h, got %h", cycles, shadow[0], head);
            if (accepted_read) begin
                for (index = 1; index < used; index = index + 1)
                    shadow[index-1] = shadow[index];
                used = used - 1;
                pops = pops + 1;
            end
            if (accepted_write) begin
                if (used >= DEPTH) $fatal(1, "FIFO accepted overflow");
                shadow[used] = data;
                used = used + 1;
                pushes = pushes + 1;
            end
            clk = 1;
            #5;
            if (level !== used) $fatal(1, "invalid post-edge level");
            if (trace) $display("trace %0d %0d %0d %0d", old, accepted_write, accepted_read, level);
            clk = 0;
            cycles = cycles + 1;
        end
    endtask

    task fill;
        integer slot;
        begin
            for (slot = 0; slot < DEPTH; slot = slot + 1) step(1, 0, slot);
        end
    endtask

    initial begin
        trace = $test$plusargs("trace");
        headroom = $test$plusargs("headroom");
        initialize;
        fill;
        step(1, 0, 0);  // overflow request
        if (headroom) step(0, 1, 0);
        saved = cycles;
        for (i = 0; i < 2048; i = i + 1) begin
            step(1, 1, i + DEPTH);
            if (!accepted_read) $fatal(1, "an exchange must pop");
            if (!accepted_write) step(1, 0, i + DEPTH);
            if (!accepted_write || used != DEPTH - headroom) $fatal(1, "the exchange must restore occupancy");
        end
        $display("exchange %0d %0d", 2048, cycles - saved);

        saved = pops;
        for (i = 0; i < 2048; i = i + 1) step(1, 1, i);
        ordinary = pops - saved;
        $display("stream %0d %0d", ordinary, 2048);

        initialize;
        step(0, 1, 0);  // underflow request
        for (i = 0; i < 10000; i = i + 1) begin
            rng = rng * 32'd1664525 + 32'd1013904223;
            step(rng[30], rng[31], rng[15:0]);
        end
        while (used > 0) step(0, 1, 0);
        $display("checked %0d %0d %0d", cycles, pushes, pops);
        $finish;
    end
endmodule
