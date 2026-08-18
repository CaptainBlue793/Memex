# Paxos

Paxos is a family of consensus protocols for agreeing on a single value across a
cluster of unreliable servers. It predates Raft and is widely regarded as hard to
understand and harder to implement correctly.

Basic Paxos runs in two phases. In the **prepare** phase a proposer sends a
proposal number to the acceptors; in the **accept** phase it asks them to accept a
value. A value is chosen once a majority quorum of acceptors has accepted it.

Basic Paxos has no stable leader — any proposer may propose at any time, so two
proposers can repeatedly pre-empt each other and stall progress. Multi-Paxos adds
a distinguished proposer to avoid that.
