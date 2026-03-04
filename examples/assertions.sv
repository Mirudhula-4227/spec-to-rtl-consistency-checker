// Auto-generated SVA bundle

property p_REQ_RST; @(posedge clk) (rst_n == 0) |-> (valid == 0); endproperty\nassert property(p_REQ_RST);

property p_REQ_GNT; @(posedge clk) disable iff (!rst_n) (req  and  ready) |=> (grant == 1); endproperty\nassert property(p_REQ_GNT);

property p_REQ_SAFE; @(posedge clk) disable iff (!rst_n) (busy == 0) |-> !(ack == 1); endproperty\nassert property(p_REQ_SAFE);
