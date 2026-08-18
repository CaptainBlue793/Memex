# pix2pix

pix2pix is a conditional GAN for **paired** image-to-image translation. Every
training example is an aligned pair — an input image and the exact target it should
produce, such as an edge map and the photograph it was traced from.

Its objective combines an adversarial loss with an **L1 reconstruction loss** against
the ground-truth image; L1 rather than L2 because L2 produces blurrier output. The
generator is a U-Net with skip connections and the discriminator is a **PatchGAN**
that judges local patches rather than the whole image at once.

The demand for matched pairs is the practical limitation: for many domains such a
dataset simply does not exist.
