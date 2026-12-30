PRESETS = {
    "4-Bit Synchronous Counter": {
        "description": "4-bit up-counter with asynchronous active-high reset and self-checking count verification.",
        "design": """`timescale 1ns/1ps
module counter4(
  input wire clk,
  input wire rst,
  output reg [3:0] count
);
  always @(posedge clk or posedge rst) begin
    if (rst)
      count <= 4'b0000;
    else
      count <= count + 4'd1;
  end
endmodule""",
        "tb": """`timescale 1ns/1ps
module tb;
  reg clk = 0;
  reg rst = 0;
  wire [3:0] count;
  integer pass_count = 0;
  integer fail_count = 0;

  counter4 uut(.clk(clk), .rst(rst), .count(count));

  always #5 clk = ~clk;

  initial begin
    $dumpfile("wave.vcd");
    $dumpvars(0, tb);

    // Clean async reset pulse (0 -> 1 -> 0)
    #2 rst = 1;
    #8 rst = 0;

    // Check reset state
    if (count === 4'd0) pass_count = pass_count + 1;
    else begin
      fail_count = fail_count + 1;
      $display("[FAIL] Expected 0 after reset, got %0d", count);
    end

    // Run 8 clock cycles
    repeat (8) @(posedge clk);
    #1;
    if (count === 4'd8) pass_count = pass_count + 1;
    else begin
      fail_count = fail_count + 1;
      $display("[FAIL] Expected 8 after 8 cycles, got %0d", count);
    end

    $display("PASS_COUNT=%0d FAIL_COUNT=%0d", pass_count, fail_count);
    if (fail_count == 0) $display("[PASS] Counter verified.");
    $finish;
  end
endmodule""",
    },
    "4-Bit Magnitude Comparator (256-Vector DV)": {
        "description": "Combinational 4-bit comparator verified exhaustively across all 256 input pairs using 4-state === assertions.",
        "design": """`timescale 1ns/1ps
module comp4(
  input wire [3:0] a,
  input wire [3:0] b,
  output wire lt,
  output wire gt,
  output wire eq
);
  assign lt = (a < b);
  assign gt = (a > b);
  assign eq = (a == b);
endmodule""",
        "tb": """`timescale 1ns/1ps
module tb;
  reg [3:0] a, b;
  wire lt, gt, eq;
  integer i, j;
  integer pass_count = 0;
  integer fail_count = 0;

  comp4 uut(.a(a), .b(b), .lt(lt), .gt(gt), .eq(eq));

  initial begin
    $dumpfile("wave.vcd");
    $dumpvars(0, tb);

    for (i = 0; i < 16; i = i + 1) begin
      for (j = 0; j < 16; j = j + 1) begin
        a = i[3:0];
        b = j[3:0];
        #5;
        if ((lt === (i < j)) && (gt === (i > j)) && (eq === (i == j))) begin
          pass_count = pass_count + 1;
        end else begin
          fail_count = fail_count + 1;
          $display("[FAIL] a=%0d b=%0d -> lt=%b gt=%b eq=%b", a, b, lt, gt, eq);
        end
      end
    end

    $display("PASS_COUNT=%0d FAIL_COUNT=%0d", pass_count, fail_count);
    if (fail_count == 0) $display("[PASS] All 256 comparator vectors passed.");
    $finish;
  end
endmodule""",
    },
    "1011 Overlapping Sequence Detector (Mealy FSM)": {
        "description": "Synthesizable Mealy FSM detecting overlapping '1011' bitstreams without inferred latches.",
        "design": """`timescale 1ns/1ps
module seq_det_1011(
  input wire clk,
  input wire rst,
  input wire din,
  output reg dout
);
  localparam [1:0] S0 = 2'd0,
                   S1 = 2'd1,
                   S2 = 2'd2,
                   S3 = 2'd3;

  reg [1:0] state, next_state;

  always @(posedge clk or posedge rst) begin
    if (rst)
      state <= S0;
    else
      state <= next_state;
  end

  always @(*) begin
    next_state = S0;
    dout = 1'b0;
    case (state)
      S0: next_state = din ? S1 : S0;
      S1: next_state = din ? S1 : S2;
      S2: next_state = din ? S3 : S0;
      S3: begin
        if (din) begin
          next_state = S1; // Overlapping: trailing '1' starts next sequence
          dout = 1'b1;
        end else begin
          next_state = S2;
        end
      end
      default: next_state = S0;
    endcase
  end
endmodule""",
        "tb": """`timescale 1ns/1ps
module tb;
  reg clk = 0;
  reg rst = 0;
  reg din = 0;
  wire dout;

  reg [0:7] stream = 8'b10110110;
  reg [0:7] exp    = 8'b00010010; // Two overlapping detections
  integer idx;
  integer pass_count = 0;
  integer fail_count = 0;

  seq_det_1011 uut(.clk(clk), .rst(rst), .din(din), .dout(dout));

  always #5 clk = ~clk;

  initial begin
    $dumpfile("wave.vcd");
    $dumpvars(0, tb);

    #2 rst = 1;
    #8 rst = 0;

    for (idx = 0; idx < 8; idx = idx + 1) begin
      @(negedge clk);
      din = stream[idx];
      #1;
      if (dout === exp[idx]) begin
        pass_count = pass_count + 1;
      end else begin
        fail_count = fail_count + 1;
        $display("[FAIL] Bit %0d (din=%b): expected dout=%b, got %b", idx, din, exp[idx], dout);
      end
    end

    #10;
    $display("PASS_COUNT=%0d FAIL_COUNT=%0d", pass_count, fail_count);
    if (fail_count == 0) $display("[PASS] Overlapping 1011 FSM verified.");
    $finish;
  end
endmodule""",
    },
    "Synchronous FIFO (4x8-bit)": {
        "description": "Parameterized synchronous FIFO with full/empty pointer wrap-around flags and data-integrity testbench.",
        "design": """`timescale 1ns/1ps
module sync_fifo #(
  parameter WIDTH = 8
)(
  input wire clk,
  input wire rst,
  input wire wr_en,
  input wire rd_en,
  input wire [WIDTH-1:0] din,
  output reg [WIDTH-1:0] dout,
  output wire full,
  output wire empty
);
  reg [WIDTH-1:0] mem [0:3];
  reg [2:0] wr_ptr, rd_ptr;

  assign empty = (wr_ptr == rd_ptr);
  assign full  = (wr_ptr[2] != rd_ptr[2]) && (wr_ptr[1:0] == rd_ptr[1:0]);

  always @(posedge clk or posedge rst) begin
    if (rst) begin
      wr_ptr <= 3'd0;
      rd_ptr <= 3'd0;
      dout   <= {WIDTH{1'b0}};
    end else begin
      if (wr_en && !full) begin
        mem[wr_ptr[1:0]] <= din;
        wr_ptr <= wr_ptr + 3'd1;
      end
      if (rd_en && !empty) begin
        dout <= mem[rd_ptr[1:0]];
        rd_ptr <= rd_ptr + 3'd1;
      end
    end
  end
endmodule""",
        "tb": """`timescale 1ns/1ps
module tb;
  reg clk = 0, rst = 0, wr_en = 0, rd_en = 0;
  reg [7:0] din = 8'h00;
  wire [7:0] dout;
  wire full, empty;

  reg [7:0] test_vec [0:3];
  integer k;
  integer pass_count = 0;
  integer fail_count = 0;

  sync_fifo uut(
    .clk(clk), .rst(rst), .wr_en(wr_en), .rd_en(rd_en),
    .din(din), .dout(dout), .full(full), .empty(empty)
  );

  always #5 clk = ~clk;

  initial begin
    $dumpfile("wave.vcd");
    $dumpvars(0, tb);

    test_vec[0] = 8'hA1;
    test_vec[1] = 8'hB2;
    test_vec[2] = 8'hC3;
    test_vec[3] = 8'hD4;

    #2 rst = 1;
    #8 rst = 0;

    // Verify initially empty
    if (empty === 1'b1 && full === 1'b0) pass_count = pass_count + 1;
    else fail_count = fail_count + 1;

    // Push 4 bytes
    for (k = 0; k < 4; k = k + 1) begin
      @(negedge clk);
      wr_en = 1'b1;
      din = test_vec[k];
    end
    @(negedge clk);
    wr_en = 1'b0;
    #1;

    // Verify full flag
    if (full === 1'b1 && empty === 1'b0) pass_count = pass_count + 1;
    else begin
      fail_count = fail_count + 1;
      $display("[FAIL] Expected FIFO full=1, empty=0");
    end

    // Pop 4 bytes and verify order
    for (k = 0; k < 4; k = k + 1) begin
      @(negedge clk);
      rd_en = 1'b1;
      @(posedge clk);
      #1;
      if (dout === test_vec[k]) pass_count = pass_count + 1;
      else begin
        fail_count = fail_count + 1;
        $display("[FAIL] Pop %0d: expected 0x%h, got 0x%h", k, test_vec[k], dout);
      end
    end
    @(negedge clk);
    rd_en = 1'b0;
    #1;

    // Verify empty again
    if (empty === 1'b1) pass_count = pass_count + 1;
    else fail_count = fail_count + 1;

    $display("PASS_COUNT=%0d FAIL_COUNT=%0d", pass_count, fail_count);
    if (fail_count == 0) $display("[PASS] Synchronous FIFO verified.");
    $finish;
  end
endmodule""",
    },
}