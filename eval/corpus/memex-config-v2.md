# Memex Retrieval Config — v2 (current)

The retrieval settings in use now.

    chunk_size:           800
    chunk_overlap:        100
    embedding.model:      BAAI/bge-m3
    embedding.dim:       1024
    vector_store.top_k:    50
    reranker.top_n:         8
    retrieval.hybrid:      true
    retrieval.rrf_k:        60

v2 widened the candidate pool from 20 to 50 so the cross-encoder has more to work
with, and switched hybrid retrieval on so BM25 keyword hits are fused with the dense
results by Reciprocal Rank Fusion.
