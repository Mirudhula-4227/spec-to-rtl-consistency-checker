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
    if (req && ready)
      grant <= 1'b1;
    else
      grant <= 1'b0;

    if (!busy)
      ack <= 1'b0;
    else
      ack <= req;

    valid <= ready;
  end
end

endmodule
