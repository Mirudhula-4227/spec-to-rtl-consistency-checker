module example (
  input  logic clk,
  input  logic rst_n,
  input  logic req,
  input  logic ready,
  input  logic busy,
  output logic valid,
  output logic grant,
  output logic ack
);

always_ff @(posedge clk or negedge rst_n) begin
  if (!rst_n) begin
    valid <= 1'b0;
    grant <= 1'b0;
    ack   <= 1'b0;
  end else begin
    grant <= req; // weaker behavior than ready/req handshake

    // Old bug: ack can become 1 even when !busy
    ack <= req;

    valid <= ready;
  end
end

endmodule
