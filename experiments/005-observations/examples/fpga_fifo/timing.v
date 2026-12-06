// Same endpoint registers in both builds, so the path from a request
// through the refusal signal to the output is a clock-to-clock path.
module timing #(parameter DEPTH = 16, WIDTH = 8) (
    input clk, reset, wr, rd,
    input [WIDTH-1:0] data,
    output reg full, empty,
    output reg [$clog2(DEPTH):0] level,
    output reg [WIDTH-1:0] head
);
    reg reset_q, wr_q, rd_q;
    reg [WIDTH-1:0] data_q;
    wire full_i, empty_i;
    wire [$clog2(DEPTH):0] level_i;
    wire [WIDTH-1:0] head_i;
    fifo_io #(.DEPTH(DEPTH), .WIDTH(WIDTH))
        u_fifo(clk, reset_q, wr_q, rd_q, data_q, full_i, empty_i, level_i, head_i);
    always @(posedge clk) begin
        reset_q <= reset;
        wr_q <= wr;
        rd_q <= rd;
        data_q <= data;
        full <= full_i;
        empty <= empty_i;
        level <= level_i;
        head <= head_i;
    end
endmodule
