# ZAB — ZooKeeper Atomic Broadcast

ZAB is the atomic broadcast protocol behind Apache ZooKeeper. Like Raft it is
leader-based: one server is elected leader, and every state change is broadcast
from that leader to the followers in order.

ZAB divides time into numbered **epochs**. Each new leader starts a new epoch, and
a recovery phase brings the followers up to the leader's history before normal
broadcast resumes.

Where Raft is a general replicated-log algorithm, ZAB was designed around
primary-order delivery for a replicated state machine serving a filesystem-like
namespace.
