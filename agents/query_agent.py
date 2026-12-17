# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  agents/query_agent.py
#  Retrieves the most relevant chunks for a query. Supports HYBRID retrieval:
#  dense (BGE-M3 vectors via ChromaDB) + sparse (BM25 keyword via SQLite FTS5),
#  fused with Reciprocal Rank Fusion. Dense semantics + keyword precision on
#  exact identifiers (names, codes) that embeddings alone miss.
# ─────────────────────────────────────────

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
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


@dataclass(frozen=True)
class RetrievalFilters:
    """
    Optional scope restrictions applied to a retrieval, set from the UI sidebar.

    Empty/None fields mean "no restriction", so a default instance is a no-op.
    Frozen because QueryAgent treats these as read-only and Streamlit reuses the
    same object across reruns.
    """
    extensions: tuple[str, ...] = ()        # e.g. ('.md', '.pdf') — matched lowercase
    folders: tuple[str, ...] = ()           # match any file under one of these dirs
    modified_after: float | None = None     # POSIX mtime; keep files newer than this

    @property
    def active(self) -> bool:
        return bool(self.extensions or self.folders or self.modified_after)

    def describe(self) -> str:
        """Short human-readable summary, for logs and the UI."""
        parts = []
        if self.extensions:
            parts.append(" ".join(self.extensions))
        if self.folders:
            parts.append(
                Path(self.folders[0]).name or self.folders[0]
                if len(self.folders) == 1
                else f"{len(self.folders)} folders"
            )
        if self.modified_after:
            parts.append(
                "modified after "
                + datetime.fromtimestamp(self.modified_after).strftime("%Y-%m-%d")
            )
        return " · ".join(parts)


# How much wider to cast the net when filters are active, since post-filtering
# throws candidates away after retrieval.
_FILTER_POOL_FACTOR = 4


def passes_filters(path: str, filters: RetrievalFilters) -> bool:
    """
    Whether a file is inside the requested scope.

    The modified-date check stats the file on disk rather than reading a stored
    timestamp — the index doesn't carry one, and the on-disk mtime is both
    authoritative and current. A missing file (deleted since indexing) simply
    fails the filter.
    """
    p = Path(path)
    if filters.extensions and p.suffix.lower() not in {e.lower() for e in filters.extensions}:
        return False
    if filters.folders and not any(p.is_relative_to(folder) for folder in filters.folders):
        return False
    if filters.modified_after is not None:
        try:
            return p.stat().st_mtime >= filters.modified_after
        except OSError:
            return False
    return True


def _apply_post_filters(
    chunks: list[RetrievedChunk],
    filters: RetrievalFilters,
) -> list[RetrievedChunk]:
    """
    Drop chunks that fall outside the requested scope, preserving rank order.

    Extensions are re-checked here even though ChromaDB already filtered the
    dense side: the BM25 half of hybrid retrieval has no extension filter, so
    keyword-only hits would otherwise slip through unfiltered.

    Each file is checked once, however many chunks it contributes.
    """
    verdicts = {
        path: passes_filters(path, filters)
        for path in {chunk.file_path for chunk in chunks}
    }
    return [chunk for chunk in chunks if verdicts[chunk.file_path]]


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
        filters: RetrievalFilters | None = None,
    ) -> list[RetrievedChunk]:
        """
        Fetch the top-k most relevant chunks for the query.

        Args:
            query:   The user's natural-language question.
            top_k:   Number of chunks to retrieve (default from config).
            filters: Optional scope restrictions (file type / folder / modified
                     date). See the filtering note below.

        Filtering strategy — file type is pushed down into ChromaDB as a `where`
        clause, so the dense search picks its neighbours from inside the filtered
        set rather than wasting them on rows that get discarded. Folder and date
        can't be pushed down (folders need prefix matching, and the file's mtime
        isn't in the chunk metadata), so they're applied to the fused results
        afterwards. To stop that post-filter from starving the answer, the
        candidate pool is widened while any filter is active.

        Returns:
            RetrievedChunk objects, most relevant first.
        """
        if not query or not query.strip():
            log.warning("Empty query passed to QueryAgent")
            return []

        # Never the text: the log outlives a deleted chat.
        log.info(f"QueryAgent retrieving ({len(query)} chars)")

        filters = filters or RetrievalFilters()

        # Resolve the size only when something here actually needs it — RRF needs
        # a fixed limit, and post-filters need a pool to over-fetch into. A plain
        # dense query without filters lets the vector store apply its own default.
        if self.hybrid or filters.active:
            k = top_k or self.vector_store.top_k
            # Post-filters discard results after retrieval, so cast a wider net.
            pool = k * _FILTER_POOL_FACTOR if filters.active else k
        else:
            k = pool = top_k

        query_vector = self.embedder.embed_query(query)
        where = self._where_clause(filters)
        dense = self.vector_store.query(query_vector, top_k=pool, where=where)

        chunks = self._fuse(query, dense, pool) if self.hybrid else [_to_chunk(d) for d in dense]

        if filters.active:
            before = len(chunks)
            chunks = _apply_post_filters(chunks, filters)
            log.info(
                f"QueryAgent filters [{filters.describe()}] kept "
                f"{len(chunks)}/{before} chunks"
            )

        return chunks[:k] if k else chunks

    def keyword_matches(
        self, query: str, filters: RetrievalFilters | None = None, limit: int = 10
    ) -> list[RetrievedChunk]:
        """Chunks sharing the query's rarest words, best first. No meaning involved."""
        if self.manifest is None:
            return []
        filters = filters or RetrievalFilters()
        pool = limit * _FILTER_POOL_FACTOR if filters.active else limit
        ids = [cid for cid, _ in self.manifest.keyword_search(query, pool)]
        found = self.vector_store.get_by_ids(ids)
        chunks = [
            _to_chunk({"id": cid, "distance": 1.0, **found[cid]}) for cid in ids if cid in found
        ]
        return _apply_post_filters(chunks, filters)[:limit]

    @staticmethod
    def _where_clause(filters: RetrievalFilters) -> dict | None:
        """Chroma `where` for the one filter it can evaluate natively."""
        exts = [e.lower() for e in filters.extensions]
        if not exts:
            return None
        # Chroma rejects a bare {"k": {"$in": [...]}} with a single value in some
        # versions; the equality form is universally accepted.
        return {"extension": exts[0]} if len(exts) == 1 else {"extension": {"$in": exts}}

    def _fuse(self, query: str, dense: list[dict], k: int) -> list[RetrievedChunk]:
        """Hybrid path: fuse dense + BM25 keyword results with RRF."""
        if self.manifest is None:
            return [_to_chunk(d) for d in dense]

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
