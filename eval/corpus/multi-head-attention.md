# Multi-Head Attention

Multi-head attention runs several attention operations in parallel instead of one.
The model projects the queries, keys, and values into `h` lower-dimensional
subspaces, computes attention independently inside each **head**, concatenates the
results, and projects them back.

A single head averages over everything it attends to, which blurs distinct
relationships together. Several heads let the model track different kinds of
relationship at once — one head may follow syntactic agreement while another
follows coreference.

Total computation stays roughly constant, because each head is correspondingly
narrower.
