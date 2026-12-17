# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_precision.py
#  The search models share the GPU with the LLM.
#  At full precision the three don't fit on 16 GB,
#  and re-ranking stalls for minutes.
# ─────────────────────────────────────────

import pytest
import torch

from agents.reranker import ReRanker
from ingestion.embedder import Embedder
from utils.precision import dtype_for


@pytest.mark.parametrize("device, expected", [
    ("cuda", torch.float16),
    ("cuda:0", torch.float16),
    ("cpu", torch.float32),      # half precision is slow or unsupported on CPUs
])
def test_half_precision_is_used_on_the_gpu_only(device, expected):
    assert dtype_for(device) == expected


def test_embedder_loads_at_the_precision_for_its_device():
    embedder = Embedder()
    assert next(embedder._model.parameters()).dtype == dtype_for(embedder.device)


def test_reranker_loads_at_the_precision_for_its_device():
    device = "cuda" if torch.cuda.is_available() else "cpu"
    assert next(ReRanker()._model.model.parameters()).dtype == dtype_for(device)
