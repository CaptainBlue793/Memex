# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_vector_store.py
#  Unit tests for storage/vector_store.py
#  Uses a temporary ChromaDB directory so
#  tests never touch the real data/chroma/.
# ─────────────────────────────────────────

import pytest
import random

from storage.vector_store import VectorStore

DIM = 384  # must match embedder dimension


def _random_vector(dim: int = DIM) -> list[float]:
    """Generate a random normalised vector for testing."""
    import math
    vec = [random.gauss(0, 1) for _ in range(dim)]
    magnitude = math.sqrt(sum(v ** 2 for v in vec))
    return [v / magnitude for v in vec]


@pytest.fixture
def store(tmp_path):
    """Fresh VectorStore backed by a temp directory for each test."""
    return VectorStore(chroma_dir=tmp_path / "chroma")


@pytest.fixture
def sample_data():
    """Three chunks ready to upsert."""
    return {
        "ids": ["id-1", "id-2", "id-3"],
        "embeddings": [_random_vector() for _ in range(3)],
        "documents": [
            "LangGraph is an agent orchestration library.",
            "ChromaDB stores embeddings on disk locally.",
            "Ollama runs language models without internet.",
        ],
        "metadatas": [
            {"file_path": "/docs/a.md", "file_name": "a.md", "extension": ".md", "chunk_index": 0, "char_count": 45},
            {"file_path": "/docs/b.md", "file_name": "b.md", "extension": ".md", "chunk_index": 0, "char_count": 42},
            {"file_path": "/docs/c.md", "file_name": "c.md", "extension": ".md", "chunk_index": 0, "char_count": 43},
        ],
    }


# ── Upsert ─────────────────────────────────

class TestUpsert:

    def test_upsert_increases_count(self, store, sample_data):
        assert store.count() == 0
        store.upsert(**sample_data)
        assert store.count() == 3

    def test_upsert_empty_ids_does_nothing(self, store):
        store.upsert(ids=[], embeddings=[], documents=[], metadatas=[])
        assert store.count() == 0

    def test_upsert_updates_existing_chunk(self, store, sample_data):
        store.upsert(**sample_data)
        # Re-upsert with same id but different document
        store.upsert(
            ids=["id-1"],
            embeddings=[_random_vector()],
            documents=["Updated content."],
            metadatas=[{"file_path": "/docs/a.md", "file_name": "a.md",
                        "extension": ".md", "chunk_index": 0, "char_count": 15}],
        )
        # Count should still be 3 (upsert, not insert)
        assert store.count() == 3


# ── Query ──────────────────────────────────

class TestQuery:

    def test_query_returns_results(self, store, sample_data):
        store.upsert(**sample_data)
        results = store.query(_random_vector(), top_k=2)
        assert len(results) == 2

    def test_query_result_structure(self, store, sample_data):
        store.upsert(**sample_data)
        results = store.query(_random_vector(), top_k=1)
        r = results[0]
        assert "id" in r
        assert "document" in r
        assert "metadata" in r
        assert "distance" in r

    def test_query_empty_store_returns_empty(self, store):
        results = store.query(_random_vector())
        assert results == []

    def test_query_top_k_capped_at_collection_size(self, store, sample_data):
        store.upsert(**sample_data)
        # Ask for more than exist
        results = store.query(_random_vector(), top_k=100)
        assert len(results) == 3

    def test_query_distances_are_floats(self, store, sample_data):
        store.upsert(**sample_data)
        results = store.query(_random_vector(), top_k=3)
        for r in results:
            assert isinstance(r["distance"], float)

    def test_query_metadata_preserved(self, store, sample_data):
        store.upsert(**sample_data)
        results = store.query(sample_data["embeddings"][0], top_k=1)
        meta = results[0]["metadata"]
        assert "file_path" in meta
        assert "file_name" in meta


# ── Delete ─────────────────────────────────

class TestDelete:

    def test_delete_removes_chunks(self, store, sample_data):
        store.upsert(**sample_data)
        store.delete(["id-1", "id-2"])
        assert store.count() == 1

    def test_delete_empty_list_does_nothing(self, store, sample_data):
        store.upsert(**sample_data)
        store.delete([])
        assert store.count() == 3

    def test_delete_by_file(self, store, sample_data):
        store.upsert(**sample_data)
        store.delete_by_file("/docs/a.md", ["id-1"])
        assert store.count() == 2


# ── Stats & reset ──────────────────────────

class TestStatsAndReset:

    def test_count_starts_at_zero(self, store):
        assert store.count() == 0

    def test_reset_empties_collection(self, store, sample_data):
        store.upsert(**sample_data)
        assert store.count() == 3
        store.reset()
        assert store.count() == 0

# ── Which embedder built the index ─────────

import json

SMALL = [0.1, 0.2, 0.3, 0.4]


def _add_one(store):
    store.upsert(ids=["a"], embeddings=[SMALL], documents=["x"], metadatas=[{"p": "x"}])


class TestEmbedderRecord:

    def test_legacy_store_is_adopted_not_reset(self, store):     # vectors, no embedder.json
        _add_one(store)
        assert store.embedder_changed("BAAI/bge-m3", 4) is False
        assert store.ensure_embedder("BAAI/bge-m3", 4) is False
        assert store.count() == 1
        record = json.loads((store.chroma_dir / "embedder.json").read_text(encoding="utf-8"))
        assert record == {"model": "BAAI/bge-m3", "dim": 4}

    def test_same_size_different_model_resets(self, store):
        _add_one(store)
        store.ensure_embedder("BAAI/bge-m3", 4)
        assert store.embedder_changed("other/model-4d", 4) is True
        assert store.ensure_embedder("other/model-4d", 4) is True
        assert store.count() == 0
        record = json.loads((store.chroma_dir / "embedder.json").read_text(encoding="utf-8"))
        assert record["model"] == "other/model-4d"

    def test_legacy_store_with_another_size_resets(self, store):
        _add_one(store)
        assert store.embedder_changed("BAAI/bge-m3", 1024) is True
        assert store.ensure_embedder("BAAI/bge-m3", 1024) is True and store.count() == 0

    def test_same_model_is_left_alone(self, store):
        _add_one(store)
        store.ensure_embedder("BAAI/bge-m3", 4)
        assert store.ensure_embedder("BAAI/bge-m3", 4) is False and store.count() == 1

    def test_empty_store_never_counts_as_changed(self, store):
        assert store.embedder_changed("anything", 4) is False

    def test_model_name_case_and_spaces_are_not_a_change(self, store):
        # Hugging Face model ids are case-insensitive; a hand-edited .env
        # must not wipe hours of indexing.
        _add_one(store)
        store.ensure_embedder("BAAI/bge-m3", 4)
        assert store.embedder_changed(" baai/BGE-M3 ", 4) is False
