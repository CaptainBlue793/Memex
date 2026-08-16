# Attention Mechanism

The attention mechanism lets a neural network weigh the relevance of different
input tokens when producing each part of its output, instead of compressing the
whole input into a single fixed vector.

**Self-attention**, the core of the Transformer architecture, computes three
vectors for every token — a query, a key, and a value — and uses the query-key
similarities to decide how much each token attends to the others.

This is what allows Transformers to model long-range dependencies in text.
