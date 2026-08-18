# FAISS

FAISS is a similarity-search **library**, not a database. It provides fast
nearest-neighbour indexes over dense vectors and leaves storage, metadata, and
persistence to whatever application wraps it.

It ships several index types with different speed/accuracy trade-offs: a flat index
for exact brute-force search, **IVF** for inverted-file clustering, **HNSW** for
graph-based approximate search, and product quantization to compress the vectors
themselves.

FAISS has first-class GPU support, which is what makes billion-scale collections
practical.
