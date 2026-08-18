# Memex Retrieval Config — v1 (deprecated)

The original retrieval settings, kept only for reference. Do not use these values;
see the v2 notes for what replaced them.

    chunk_size:           500
    chunk_overlap:         50
    embedding.model:      sentence-transformers/all-MiniLM-L6-v2
    embedding.dim:        384
    vector_store.top_k:    20
    reranker.top_n:         5
    retrieval.hybrid:     false
    retrieval.rrf_k:      n/a  (no fusion — dense search only)

v1 was dense-only. With no keyword index behind it, exact identifiers, filenames,
and error codes were missed routinely.
