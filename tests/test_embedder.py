# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_embedder.py
#  Unit tests for ingestion/embedder.py
# ─────────────────────────────────────────

import pytest
from ingestion.chunker import Chunk
from ingestion.embedder import Embedder

# Note: the vector dimension depends on the configured embedding model
# (384 for MiniLM, 768 for MPNet, 1024 for BGE-M3, …), so tests assert
# against the embedder's own reported dimension rather than a hard-coded value.


@pytest.fixture(scope="module")
def embedder():
    """Shared embedder instance — model loads once for the whole module."""
    return Embedder()


@pytest.fixture
def sample_chunks():
    return [
        Chunk(text="LangGraph is a multi-agent orchestration framework.", index=0, char_count=51, file_path="notes.md"),
        Chunk(text="ChromaDB stores vector embeddings on disk.", index=1, char_count=41, file_path="notes.md"),
        Chunk(text="Ollama runs large language models locally.", index=2, char_count=41, file_path="notes.md"),
    ]


# ── embed_chunks ───────────────────────────

class TestEmbedChunks:

    def test_returns_list(self, embedder, sample_chunks):
        result = embedder.embed_chunks(sample_chunks)
        assert isinstance(result, list)

    def test_one_vector_per_chunk(self, embedder, sample_chunks):
        result = embedder.embed_chunks(sample_chunks)
        assert len(result) == len(sample_chunks)

    def test_vectors_have_correct_dimension(self, embedder, sample_chunks):
        result = embedder.embed_chunks(sample_chunks)
        dim = embedder.embedding_dim
        for vec in result:
            assert len(vec) == dim, f"Expected {dim} dims, got {len(vec)}"

    def test_vectors_are_lists_of_floats(self, embedder, sample_chunks):
        result = embedder.embed_chunks(sample_chunks)
        for vec in result:
            assert all(isinstance(v, float) for v in vec)

    def test_empty_chunks_returns_empty_list(self, embedder):
        result = embedder.embed_chunks([])
        assert result == []

    def test_different_texts_produce_different_vectors(self, embedder, sample_chunks):
        result = embedder.embed_chunks(sample_chunks)
        # Vectors for different texts should not be identical
        assert result[0] != result[1]
        assert result[1] != result[2]

    def test_same_text_produces_same_vector(self, embedder):
        chunk_a = Chunk(text="deterministic embedding test", index=0, char_count=28, file_path="a.txt")
        chunk_b = Chunk(text="deterministic embedding test", index=1, char_count=28, file_path="b.txt")
        results = embedder.embed_chunks([chunk_a, chunk_b])
        assert results[0] == results[1]

    def test_normalised_vectors_have_unit_length(self, embedder, sample_chunks):
        import math
        result = embedder.embed_chunks(sample_chunks)
        for vec in result:
            magnitude = math.sqrt(sum(v ** 2 for v in vec))
            assert abs(magnitude - 1.0) < 1e-5, (
                f"Vector not normalised — magnitude={magnitude:.6f}"
            )


# ── embed_query ────────────────────────────

class TestEmbedQuery:

    def test_returns_list_of_floats(self, embedder):
        result = embedder.embed_query("what is LangGraph?")
        assert isinstance(result, list)
        assert all(isinstance(v, float) for v in result)

    def test_correct_dimension(self, embedder):
        result = embedder.embed_query("testing the query embedder")
        assert len(result) == embedder.embedding_dim

    def test_raises_on_empty_query(self, embedder):
        with pytest.raises(ValueError):
            embedder.embed_query("")

    def test_raises_on_whitespace_query(self, embedder):
        with pytest.raises(ValueError):
            embedder.embed_query("   ")

    def test_query_and_chunk_vectors_same_dim(self, embedder, sample_chunks):
        chunk_vecs = embedder.embed_chunks(sample_chunks)
        query_vec = embedder.embed_query("LangGraph orchestration")
        assert len(query_vec) == len(chunk_vecs[0])

    def test_strips_whitespace_from_query(self, embedder):
        """Leading/trailing whitespace should not change the embedding."""
        vec_clean = embedder.embed_query("hello world")
        vec_padded = embedder.embed_query("  hello world  ")
        assert vec_clean == vec_padded


# ── embedding_dim property ─────────────────

class TestEmbeddingDim:

    def test_embedding_dim_property(self, embedder):
        # The reported dimension must match an actual embedding's length.
        assert embedder.embedding_dim > 0
        assert embedder.embedding_dim == len(embedder.embed_query("dimension check"))