# StarGAN

StarGAN performs image-to-image translation across **many domains using a single
generator**, rather than training a separate model for every pair of domains.

The generator takes the source image plus a target **domain label** and emits the
translated image. A reconstruction loss then translates that output back to the
original domain and penalises any difference from the input, while an auxiliary
domain classifier on the discriminator pushes outputs to actually land in the
requested domain.

Covering n domains therefore costs one model instead of n(n-1) of them.
