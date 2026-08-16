# CycleGAN

CycleGAN performs unpaired image-to-image translation between two domains
(for example, turning photographs into paintings) without needing matched
pairs of training images.

Its key idea is the **cycle-consistency loss**: if you translate an image to
the target domain and then translate it back, you should recover the original
image. This constraint keeps the translation faithful.

The architecture uses two generators and two discriminators, one pair for each
translation direction.
