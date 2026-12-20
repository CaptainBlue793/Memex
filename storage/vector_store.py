# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  storage/vector_store.py
#  ChromaDB wrapper — upsert, query, delete.
#  All vector operations go through this class. You never directly interact with ChromaDB in the rest of the codebase.
# ─────────────────────────────────────────

import json
from pathlib import Path
from typing import Any

import numpy as np
import yaml
import chromadb
from chromadb.config import Settings

from utils.logger import get_logger
from utils.paths import data_path

log = get_logger(__name__)


def _load_config() -> dict:
    config_path = Path(__file__).resolve().parents[1] / "config.yaml"

    if config_path.exists():
        with open(config_path) as f:
            cfg = yaml.safe_load(f)

        if cfg is not None:
            storage_cfg = cfg.get("storage", {})
            vector_cfg = cfg.get("vector_store", {})

            merged_cfg = {}
            merged_cfg.update(storage_cfg)
            merged_cfg.update(vector_cfg)

            return merged_cfg

    return {}


def _model_key(name) -> str:
    """Hugging Face model ids are case-insensitive: "BAAI/bge-m3" == "baai/BGE-M3"."""
    return str(name or "").strip().lower()


class VectorStore:
    """
    ChromaDB-backed vector store for Memex chunk embeddings.

    ChromaDB runs embedded (in-process) — no separate server needed.
    All data is persisted to disk under data/chroma/.

    Usage:
        store = VectorStore()
        store.upsert(ids=["abc"], embeddings=[[0.1, ...]], documents=["text"], metadatas=[{...}])
        results = store.query(query_embedding=[0.1, ...], top_k=20)
        store.delete(ids=["abc"])
    """

    def __init__(self, chroma_dir: str | Path | None = None):
        cfg = _load_config()

        # Directory setup
        if chroma_dir is not None:
            self.chroma_dir = Path(chroma_dir)
        else:
            self.chroma_dir = data_path(cfg.get("chroma_dir", "data/chroma"))

        self.chroma_dir.mkdir(parents=True, exist_ok=True)

        # Config values
        self.collection_name = cfg.get("collection_name", "memex")
        self.distance_metric = cfg.get("distance_metric", "cosine")
        self.top_k = cfg.get("top_k", 20)

        # Initialize client 
        self._client = chromadb.PersistentClient(
            path=str(self.chroma_dir),
            settings=Settings(anonymized_telemetry=False),
        )

        # Create or load collection
        self._collection = self._client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": self.distance_metric},
        )

        total_docs = self._collection.count()

        log.info(
            f"VectorStore ready — collection='{self.collection_name}' "
            f"path={self.chroma_dir} "
            f"docs={total_docs}"
        )

    # ── Write ──────────────────────────────

    def upsert(
        self,
        ids: list[str],
        embeddings: list[list[float]],
        documents: list[str],
        metadatas: list[dict[str, Any]],
    ) -> None:

        if not ids:
            log.warning("upsert called with empty ids — nothing to do")
            return

        # float32 array for Chroma; copy metadata dicts so we never mutate the
        # caller's objects.
        np_embeddings = np.array(embeddings, dtype=np.float32)
        typed_metadatas = [dict(m) for m in metadatas]

        self._collection.upsert(
            ids=ids,
            embeddings=np_embeddings,
            documents=documents,
            metadatas=typed_metadatas,
        )
        log.debug(f"Upserted {len(ids)} chunks into '{self.collection_name}'")

    # ── Read ───────────────────────────────

    def query(
        self,
        query_embedding: list[float],
        top_k: int | None = None,
        where: dict | None = None,
    ) -> list[dict[str, Any]]:

        total = self._collection.count()
        if total == 0:
            log.warning("Vector store is empty — no results to return")
            return []

        k = min(top_k if top_k is not None else self.top_k, total)

        query_args: dict[str, Any] = {
            "query_embeddings": [query_embedding],
            "n_results": k,
            "include": ["documents", "metadatas", "distances"],
        }
        if where is not None:
            query_args["where"] = where

        results = self._collection.query(**query_args)

        # Chroma returns each field as a one-element list of per-result lists.
        # Take that inner list (default empty) and guard element-wise in case a
        # field comes back shorter than `ids`.
        ids = (results.get("ids") or [[]])[0]
        documents = (results.get("documents") or [[]])[0]
        metadatas = (results.get("metadatas") or [[]])[0]
        distances = (results.get("distances") or [[]])[0]

        output = [
            {
                "id": ids[i],
                "document": documents[i] if i < len(documents) else "",
                "metadata": metadatas[i] if i < len(metadatas) else {},
                "distance": distances[i] if i < len(distances) else 0.0,
            }
            for i in range(len(ids))
        ]

        log.debug(f"Query returned {len(output)} chunks (top_k={k})")
        return output

    def get_by_ids(self, ids: list[str]) -> dict[str, dict[str, Any]]:
        """
        Fetch documents + metadata for specific chunk IDs. Used by hybrid
        retrieval to hydrate chunks that the keyword search found but the dense
        search didn't. Returns {chroma_id: {"document", "metadata"}}.
        """
        if not ids:
            return {}
        result = self._collection.get(ids=ids, include=["documents", "metadatas"])
        got_ids = result.get("ids") or []
        documents = result.get("documents") or []
        metadatas = result.get("metadatas") or []
        return {
            cid: {
                "document": documents[i] if i < len(documents) else "",
                "metadata": metadatas[i] if i < len(metadatas) else {},
            }
            for i, cid in enumerate(got_ids)
        }

    # ── Delete ─────────────────────────────

    def delete(self, ids: list[str]) -> None:

        if not ids:
            return

        self._collection.delete(ids=ids)

        log.debug(f"Deleted {len(ids)} chunks from '{self.collection_name}'")

    def delete_by_file(self, file_path: str, chroma_ids: list[str]) -> None:

        if not chroma_ids:
            file_name = Path(file_path).name
            log.debug(f"No chunks to delete for {file_name}")
            return

        self.delete(chroma_ids)

        file_name = Path(file_path).name

        log.info(
            f"Removed {len(chroma_ids)} chunks for {file_name}"
        )

    def all_ids(self) -> set[str]:
        """The ids of every stored chunk."""
        return set(self._collection.get(include=[])["ids"])

    # ── Stats ──────────────────────────────

    def count(self) -> int:
        total = self._collection.count()
        return total

    def current_dimension(self) -> int | None:
        """
        Return the dimensionality of the vectors currently stored, or None if
        the collection is empty. Used to detect when the embedding model has
        changed to one that produces a different-sized vector.
        """
        if self._collection.count() == 0:
            return None

        peek = self._collection.peek(limit=1)
        embeddings = peek.get("embeddings")

        if embeddings is None or len(embeddings) == 0:
            return None

        return len(embeddings[0])

    def ensure_dimension(self, dim: int) -> bool:
        """
        Make sure the stored vectors match `dim`. If the collection already holds
        vectors of a different size (the embedding model was switched), reset it
        so the next upsert can establish the new dimension cleanly.

        Returns:
            True if a reset happened (caller must force a full re-index),
            False if the dimension already matched or the store was empty.
        """
        existing = self.current_dimension()
        if existing is not None and existing != dim:
            log.warning(
                f"Embedding dimension changed ({existing} → {dim}) — "
                f"resetting vector store; a full re-index is required"
            )
            self.reset()
            return True
        return False

    # ── Which embedder built the index ─────
    #
    # Kept in a sidecar file rather than the collection's metadata: Chroma
    # refuses metadata changes that touch hnsw:space on an existing collection.

    @property
    def _embedder_file(self) -> Path:
        return self.chroma_dir / "embedder.json"

    def _stored_embedder(self) -> dict | None:
        try:
            data = json.loads(self._embedder_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def embedder_changed(self, model: str, dim: int) -> bool:
        """
        Whether the stored vectors were made by another embedder than `model`.

        An empty store never counts as changed. A store from before this
        record existed is compared by vector size only, so upgrading keeps an
        index whose model still matches.
        """
        existing_dim = self.current_dimension()
        if existing_dim is None:
            return False
        stored = self._stored_embedder()
        if stored is None:
            return existing_dim != dim
        return _model_key(stored.get("model")) != _model_key(model) or existing_dim != dim

    def ensure_embedder(self, model: str, dim: int) -> bool:
        """
        Reset the store if another embedder built it, then record `model`.

        Returns:
            True if a reset happened (caller must force a full re-index).
        """
        changed = self.embedder_changed(model, dim)
        if changed:
            log.warning(f"Embedding model changed to {model} ({dim} dim) — resetting vector store")
            self.reset()
        self._embedder_file.write_text(
            json.dumps({"model": model, "dim": dim}), encoding="utf-8"
        )
        return changed

    def reset(self) -> None:

        log.warning(
            f"Resetting collection '{self.collection_name}' — all vectors will be lost"
        )

        self._client.delete_collection(self.collection_name)

        self._collection = self._client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": self.distance_metric},
        )

        log.info("Collection reset complete")