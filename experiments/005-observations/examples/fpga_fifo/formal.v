// Independent depth-4 reference queue. Payloads and requests are symbolic.
module formal #(parameter ALLOW_EXCHANGE = 0)(input clk, reset, wr, rd, input [1:0] data);
    wire full, empty;
    wire [2:0] level;
    wire [1:0] head;
    fifo_io #(.DEPTH(4), .WIDTH(2)) dut(clk, reset, wr, rd, data, full, empty, level, head);

    reg [2:0] used;
    reg [1:0] a, b, c, d;
    wire pop = rd && used != 0;
    wire push = wr && !full;
    wire [2:0] after_pop = used - pop;
    wire [1:0] qa = pop ? b : a;
    wire [1:0] qb = pop ? c : b;
    wire [1:0] qc = pop ? d : c;

    always @(posedge clk) begin
        if (reset) begin
            used <= 0;
            a <= 0;
            b <= 0;
            c <= 0;
            d <= 0;
        end else begin
            assert(used <= 4 && level == used);
            assert(empty == (used == 0));
            assert(full == (used == 4 && !(ALLOW_EXCHANGE && rd)));
            assert(!push || after_pop < 4);
            if (used != 0) assert(head == a);
            used <= after_pop + push;
            a <= push && after_pop == 0 ? data : qa;
            b <= push && after_pop == 1 ? data : qb;
            c <= push && after_pop == 2 ? data : qc;
            d <= push && after_pop == 3 ? data : d;
        end
    end
endmodule
