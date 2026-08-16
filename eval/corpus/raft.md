# Raft Consensus

Raft is a consensus algorithm for managing a replicated log across a cluster of
servers. It was designed to be easier to understand than Paxos.

Raft elects a single **leader** that receives all client requests and
replicates log entries to the follower servers. Leader election relies on
randomized election timeouts, which make it unlikely that two servers start an
election at the same time and cause a split vote.

If the leader fails, the remaining servers hold a new election.
