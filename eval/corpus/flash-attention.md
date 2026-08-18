# FlashAttention

FlashAttention is an IO-aware **exact** attention algorithm. It returns precisely
the same result as a standard implementation — nothing is approximated, sparsified,
or dropped — yet it runs substantially faster.

The speedup comes from memory movement, not arithmetic. A standard implementation
writes the full N×N score matrix out to high-bandwidth memory and reads it back.
FlashAttention **tiles** the computation so blocks stay in fast on-chip SRAM, and
uses an online softmax so the full matrix is never materialised at all.

The payoff is memory that grows linearly rather than quadratically with sequence
length, and a large wall-clock win on long sequences.
