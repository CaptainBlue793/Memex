# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  utils/precision.py
#  Numeric precision for the search models.
# ─────────────────────────────────────────

import torch


def dtype_for(device: str) -> torch.dtype:
    """
    Half precision on a GPU, full precision on a CPU.

    The embedder and re-ranker share the GPU with the LLM. At full precision the
    three need more than 16 GB; whichever loads last spills into system memory,
    and re-ranking goes from under a second to minutes. Half precision halves
    their footprint and keeps the ranking, and its vectors match an index built
    at full precision (cosine similarity above 0.9999).
    """
    return torch.float16 if device.startswith("cuda") else torch.float32
