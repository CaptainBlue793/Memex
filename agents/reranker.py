# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  agents/reranker.py
#  Re-scores retrieved chunks using a
#  cross-encoder model for higher precision.
#  Runs fully offline via sentence-transformers.
# ─────────────────────────────────────────

import os
from pathlib import Path

import yaml
import torch
from sentence_transformers import CrossEncoder

from agents.query_agent import RetrievedChunk
from utils.logger import get_logger
from utils.precision import dtype_for

log = get_logger(__name__)


def _load_config() -> dict:
    config_path = Path(__file__).resolve().parents[1] / "config.yaml"
    if config_path.exists():
        with open(config_path) as f:
            data = yaml.safe_load(f)
        if data is not None:
            return data.get("reranker", {})
    return {}


class ReRanker:
    """
    Re-ranks a list of retrieved chunks using a cross-encoder model.

    Why re-rank?
    Bi-encoder similarity (used by QueryAgent) is fast but approximate —
    it compares query and chunk vectors independently. A cross-encoder
    reads the query and chunk *together*, producing a much more accurate
    relevance score. The cost is speed, so we only run it on the top-k
    candidates already retrieved.

    Pipeline position:
        QueryAgent → ReRanker → Summarizer

    Model:
        Configurable via `reranker.model` (env RERANKER_MODEL). The project
        ships BAAI/bge-reranker-v2-m3; a MiniLM cross-encoder is the fallback.
        Downloaded from HuggingFace on first run, cached locally.

    Usage:
        reranker = ReRanker()
        top_chunks = reranker.rerank(query, retrieved_chunks)
    """

    def __init__(self):
        cfg = _load_config()
        self.model_name = os.getenv(
            "RERANKER_MODEL",
            cfg.get("model", "cross-encoder/ms-marco-MiniLM-L-6-v2"),
        )
        self.top_n = cfg.get("top_n", 5)

        log.info(f"Loading re-ranker model: {self.model_name}")
        device = "cuda" if torch.cuda.is_available() else "cpu"
        self._model = CrossEncoder(
            self.model_name,
            device=device,
            automodel_args={"torch_dtype": dtype_for(device)},
        )
        log.info("ReRanker ready")

    def rerank(
        self,
        query: str,
        chunks: list[RetrievedChunk],
        top_n: int | None = None,
    ) -> list[RetrievedChunk]:
        """
        Re-score and re-order chunks by true relevance to the query.

        Args:
            query:  The user's original question.
            chunks: Chunks returned by QueryAgent (up to top_k).
            top_n:  How many to return after re-ranking (default from config).

        Returns:
            A shorter list of the most relevant chunks, highest score first.
            Returns input unchanged if chunks list is empty.
        """
        if not chunks:
            log.warning("ReRanker received empty chunk list")
            return []

        n = top_n or self.top_n

        log.info(f"Re-ranking {len(chunks)} chunks → top {n}")

        # Score every (query, chunk) pair together, then sort by score desc.
        pairs = [(query, chunk.text) for chunk in chunks]
        scores = self._model.predict(pairs)
        scored = sorted(zip(scores, chunks), key=lambda pair: pair[0], reverse=True)

        n = min(n, len(scored))

        # Record the cross-encoder score on each kept chunk so the UI shows true
        # post-rerank relevance rather than the original cosine distance.
        top_chunks = []
        for score, chunk in scored[:n]:
            chunk.rerank_score = float(score)
            top_chunks.append(chunk)

        log.info(
            f"Re-ranked — top score: {scored[0][0]:.4f}, "
            f"bottom kept: {scored[n - 1][0]:.4f}"
        )

        return top_chunks