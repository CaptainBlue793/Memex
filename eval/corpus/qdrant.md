# Qdrant

Qdrant is a standalone vector search server written in Rust, reached over REST or
gRPC rather than embedded in the application process.

Its distinguishing feature is **payload filtering**: arbitrary JSON is stored
alongside each vector, and filters over that payload are applied *during* the
**HNSW** graph traversal instead of before or after it — so a filtered search
neither degrades into a full scan nor comes back with too few results.

It also supports named vectors, scalar and product quantization, and horizontal
sharding across nodes.
