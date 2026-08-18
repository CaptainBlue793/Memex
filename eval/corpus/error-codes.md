# Memex Error Codes

**MEMEX-E401 — embedding dimension mismatch.** The collection was built with a
different embedding model than the one now configured. `ensure_dimension()` wipes the
collection and forces a full re-embed.

**MEMEX-E402 — manifest row without vectors.** A file is recorded in the manifest but
has no chunks in the vector store. Re-index that file to repair it.

**MEMEX-E403 — chunk id collision.** Two chunks hashed to the same id, usually
because one file was indexed twice under two different paths.

**MEMEX-E502 — Ollama unreachable.** The answer model could not be contacted on
`http://localhost:11434`. Start Ollama and retry the query.

**MEMEX-E503 — reranker model not found.** The cross-encoder is absent from the
HuggingFace cache and could not be downloaded.
