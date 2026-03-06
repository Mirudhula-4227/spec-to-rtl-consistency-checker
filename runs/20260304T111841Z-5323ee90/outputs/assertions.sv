// Auto-generated SVA bundle

property p_REQ_001; @(posedge clk) (rst_n == 0) |-> (valid == 0); endproperty
assert property(p_REQ_001);

property p_REQ_002; @(posedge clk) (rst_n == 0) |-> (grant == 0); endproperty
assert property(p_REQ_002);

property p_REQ_003; @(posedge clk) (rst_n == 0) |-> (ack == 0); endproperty
assert property(p_REQ_003);

property p_REQ_004; @(posedge clk) disable iff (!rst_n) (req  and  ready) |-> (grant == 1); endproperty
assert property(p_REQ_004);

property p_REQ_005; @(posedge clk) disable iff (!rst_n) (req  and  ready) |=> (grant == 1); endproperty
assert property(p_REQ_005);

property p_REQ_006; @(posedge clk) disable iff (!rst_n) (req) |-> (grant == 1); endproperty
assert property(p_REQ_006);

property p_REQ_007; @(posedge clk) disable iff (!rst_n) (busy == 0) |-> !(ack == 1); endproperty
assert property(p_REQ_007);

property p_REQ_008; @(posedge clk) disable iff (!rst_n) (valid == 1) |-> (ready == 1); endproperty
assert property(p_REQ_008);

property p_REQ_009; @(posedge clk) disable iff (!rst_n) (grant == 1) |-> (req == 1); endproperty
assert property(p_REQ_009);

property p_REQ_010; @(posedge clk) disable iff (!rst_n) (busy) |-> (ack == 1); endproperty
assert property(p_REQ_010);

property p_REQ_011; @(posedge clk) disable iff (!rst_n) (!busy) |-> (ack == 0); endproperty
assert property(p_REQ_011);

property p_REQ_012; @(posedge clk) disable iff (!rst_n) (ready) |-> (valid == 1); endproperty
assert property(p_REQ_012);
