# Raft — Log Replication

Once a Raft leader is established it accepts client commands, appends each one to
its own log, and sends **AppendEntries** RPCs to replicate the entry to the
followers.

An entry is **committed** once the leader has stored it on a majority of the
cluster. The leader tracks a commit index and advertises it in later AppendEntries
messages, so followers know which entries are safe to apply to their state
machines.

The **Log Matching Property** guarantees that if two logs hold an entry with the
same index and term, the logs are identical in every preceding entry. A follower
whose log has diverged has the conflicting suffix overwritten by the leader.
