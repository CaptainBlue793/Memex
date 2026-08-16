# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  agents/query_agent.py
#  Retrieves the most relevant chunks for a query. Supports HYBRID retrieval:
#  dense (BGE-M3 vectors via ChromaDB) + sparse (BM25 keyword via SQLite FTS5),
#  fused with Reciprocal Rank Fusion. Dense semantics + keyword precision on
#  exact identifiers (names, codes, filenames) that embeddings alone miss.
# ─────────────────────────────────────────

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import yaml

from ingestion.embedder import Embedder
from storage.manifest import Manifest
from storage.vector_store import VectorStore
from utils.logger import get_logger

log = get_logger(__name__)


def _load_retrieval_config() -> dict:
    config_path = Path(__file__).resolve().parents[1] / "config.yaml"
    if config_path.exists():
        with open(config_path) as f:
            data = yaml.safe_load(f)
        if data is not None:
            return data.get("retrieval", {})
    return {}


@dataclass
class RetrievedChunk:
    """A single chunk returned from the vector store."""
    id: str
    text: str
    file_path: str
    file_name: str
    extension: str
    chunk_index: int
    char_count: int
    distance: float                     # lower = more similar (cosine, from retrieval)
    rerank_score: float | None = None   # cross-encoder score (higher = better); set by ReRanker


def _to_chunk(result: dict) -> RetrievedChunk:
    """Build a RetrievedChunk from a raw vector-store result dict."""
    metadata = result.get("metadata", {})
    return RetrievedChunk(
        id=result["id"],
        text=result["document"],
        file_path=metadata.get("file_path", ""),
        file_name=metadata.get("file_name", ""),
        extension=metadata.get("extension", ""),
        chunk_index=metadata.get("chunk_index", 0),
        char_count=metadata.get("char_count", 0),
        distance=result.get("distance", 1.0),
    )


class QueryAgent:
    """
    Retrieves the most relevant chunks for a query — the first stage of the
    pipeline (QueryAgent → ReRanker → Summarizer).

    With a `manifest` and `retrieval.hybrid` enabled, it fuses dense vector
    search with BM25 keyword search via Reciprocal Rank Fusion. Without a
    manifest (or with hybrid disabled), it falls back to dense-only search.

    Usage:
        agent = QueryAgent(embedder, vector_store, manifest)
        chunks = agent.retrieve("what did I write about LangGraph?")
    """

    def __init__(
        self,
        embedder: Embedder,
        vector_store: VectorStore,
        manifest: Manifest | None = None,
    ):
        self.embedder = embedder
        self.vector_store = vector_store
        self.manifest = manifest

        cfg = _load_retrieval_config()
        self.hybrid = bool(cfg.get("hybrid", True)) and manifest is not None
        self.rrf_k = int(cfg.get("rrf_k", 60))

        log.debug(f"QueryAgent ready — hybrid={self.hybrid}")

    @staticmethod
    def _rrf(dense_ids: list[str], sparse_ids: list[str], k: int, limit: int) -> list[str]:
        """
        Reciprocal Rank Fusion: each list contributes 1/(k + rank) per id, and
        ids appearing high in BOTH lists rise to the top. Returns fused ids,
        best first, capped at `limit`.
        """
        scores: dict[str, float] = defaultdict(float)
        for rank, cid in enumerate(dense_ids):
            scores[cid] += 1.0 / (k + rank + 1)
        for rank, cid in enumerate(sparse_ids):
            scores[cid] += 1.0 / (k + rank + 1)
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        return [cid for cid, _ in ranked[:limit]]

    def retrieve(
        self,
        query: str,
        top_k: int | None = None,
        filter_extension: str | None = None,
    ) -> list[RetrievedChunk]:
        """
        Fetch the top-k most relevant chunks for the query.

        Args:
            query:            The user's natural-language question.
            top_k:            Number of chunks to retrieve (default from config).
            filter_extension: Optionally restrict to a file type, e.g. '.md'
                              (dense-only — keyword search is not extension-filtered).

        Returns:
            RetrievedChunk objects, most relevant first.
        """
        if not query or not query.strip():
            log.warning("Empty query passed to QueryAgent")
            return []

        preview = f"{query[:80]}..." if len(query) > 80 else query
        log.info(f"QueryAgent retrieving for: '{preview}'")

        query_vector = self.embedder.embed_query(query)
        where = {"extension": filter_extension.lower()} if filter_extension else None
        dense = self.vector_store.query(query_vector, top_k=top_k, where=where)

        # Dense-only path: hybrid off, no manifest, or an extension filter is set
        # (FTS keyword search can't apply the extension filter).
        if not self.hybrid or self.manifest is None or filter_extension:
            chunks = [_to_chunk(d) for d in dense]
            log.info(f"QueryAgent (dense) returned {len(chunks)} chunks")
            return chunks

        # Hybrid path: fuse dense + BM25 keyword results.
        k = top_k or self.vector_store.top_k
        sparse = self.manifest.keyword_search(query, k)
        if not sparse:
            chunks = [_to_chunk(d) for d in dense]
            log.info(f"QueryAgent (dense, no keyword hits) returned {len(chunks)} chunks")
            return chunks

        dense_by_id = {d["id"]: d for d in dense}
        fused_ids = self._rrf(
            [d["id"] for d in dense],
            [cid for cid, _ in sparse],
            k=self.rrf_k,
            limit=k,
        )

        # Hydrate ids that only the keyword search found (not in the dense list).
        missing = [cid for cid in fused_ids if cid not in dense_by_id]
        hydrated = self.vector_store.get_by_ids(missing) if missing else {}

        chunks = []
        for cid in fused_ids:
            if cid in dense_by_id:
                chunks.append(_to_chunk(dense_by_id[cid]))
            elif cid in hydrated:
                h = hydrated[cid]
                chunks.append(_to_chunk({"id": cid, "document": h["document"],
                                         "metadata": h["metadata"], "distance": 1.0}))

        log.info(
            f"QueryAgent (hybrid) returned {len(chunks)} chunks "
            f"(dense={len(dense)}, keyword={len(sparse)})"
        )
        return chunks
