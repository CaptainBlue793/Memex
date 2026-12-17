# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  ingestion/embedder.py
#  Converts text chunks into vector embeddings using sentence-transformers (fully offline).
# ─────────────────────────────────────────

import os
from pathlib import Path

import numpy as np
import yaml
from sentence_transformers import SentenceTransformer

from ingestion.chunker import Chunk
from utils.logger import get_logger
from utils.precision import dtype_for

log = get_logger(__name__)


def _load_config() -> dict:
    config_path = Path(__file__).resolve().parents[1] / "config.yaml"
    cfg = {}
    if config_path.exists():
        with open(config_path) as f:
            data = yaml.safe_load(f)
        
        if data is not None:
            embedding_cfg = data.get("embedding", {}) or {}
            cfg = embedding_cfg

    # Allow environment variable override
    env_model = os.getenv("EMBED_MODEL")
    if env_model:
        cfg["model"] = env_model

    return cfg


class Embedder:
    """
    Generates dense vector embeddings for text chunks using
    sentence-transformers running locally.

    The model (all-MiniLM-L6-v2) is ~80MB and is downloaded from
    HuggingFace on first use, then cached in ~/.cache/huggingface/.

    Produces 384-dimension vectors. Normalised by default so cosine
    similarity equals dot product — efficient for ChromaDB queries.

    Usage:
        embedder = Embedder()

        # Embed a list of Chunk objects
        embeddings = embedder.embed_chunks(chunks)

        # Embed a single query string
        vector = embedder.embed_query("what did I write about LangGraph?")
    """

    def __init__(self):
        cfg = _load_config()

        self.model_name = cfg.get("model", "all-MiniLM-L6-v2")
        self.device = cfg.get("device", "cpu")
        self.batch_size = cfg.get("batch_size", 32)
        self.normalize = cfg.get("normalize_embeddings", True)

        log.info(f"Loading embedding model: {self.model_name} on {self.device}")

        self._model = SentenceTransformer(
            self.model_name,
            device=self.device,
            model_kwargs={"torch_dtype": dtype_for(self.device)},
        )

        log.info(
            f"Embedder ready — model={self.model_name} "
            f"dim={self._model.get_sentence_embedding_dimension()}"
        )

    # ── Public API ─────────────────────────

    def embed_chunks(self, chunks: list[Chunk]) -> list[list[float]]:
        """
        Generate vector embeddings for a list of Chunk objects.

        Processes in batches to avoid memory spikes on large documents.

        Args:
            chunks: List of Chunk objects from the chunker.

        Returns:
            List of embedding vectors, one per chunk, in the same order.
            Returns empty list if chunks is empty.
        """
        if not chunks:
            return []

        texts = [chunk.text for chunk in chunks]

        result: list[list[float]] = self._encode(texts).tolist()

        dim = len(result[0]) if result else 0
        log.debug(f"Embedded {len(chunks)} chunks → dim={dim}")
        return result

    def embed_query(self, query: str) -> list[float]:
        """
        Generate a single vector embedding vector for a user query.

        Uses the same model and normalisation as embed_chunks so that
        cosine similarity between query and chunk vectors is meaningful.

        Args:
            query: The user's natural-language question.

        Returns:
            A single vector embedding as a list of floats.
        """
        if not query or not query.strip():
            raise ValueError("Query string cannot be empty")

        result: list[float] = self._encode([query.strip()])[0].tolist()

        log.debug(f"Embedded query ({len(query)} chars) → dim={len(result)}")
        return result

    def _encode(self, texts: list[str]) -> np.ndarray:
        """
        Embed texts into an (N × dim) float32 array.

        Normalised here rather than by the model: on the GPU it runs at half
        precision, and rounding there leaves vectors slightly off unit length.
        """
        vectors = np.asarray(
            self._model.encode(
                texts,
                batch_size=self.batch_size,
                normalize_embeddings=False,
                show_progress_bar=False,
                convert_to_numpy=True,
            ),
            dtype=np.float32,
        )
        if self.normalize:
            norms = np.linalg.norm(vectors, axis=1, keepdims=True)
            vectors = vectors / np.maximum(norms, 1e-12)
        return vectors

    @property
    def embedding_dim(self) -> int:
        """Return the dimensionality of the embedding vectors."""
        dim = self._model.get_sentence_embedding_dimension()
        if dim is None:
            raise RuntimeError("Failed to get embedding dimension from model")
        return dim