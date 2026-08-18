# Cross-Attention

Cross-attention relates two *different* sequences rather than relating one sequence
to itself. In an encoder-decoder Transformer, the decoder's cross-attention layer
takes its **queries from the decoder** and its **keys and values from the encoder
output**.

That is what lets a translation model consult the source sentence while generating
the target one. It is also how conditioning is injected into diffusion models,
where the queries come from the image latents and the keys and values from the
text embedding.

Self-attention, by contrast, draws all three from the same sequence.
