# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_chunker.py
#  Unit tests for ingestion/chunker.py
# ─────────────────────────────────────────

import pytest
from ingestion.chunker import Chunker, Chunk


@pytest.fixture
def chunker():
    return Chunker()


@pytest.fixture
def short_text():
    return "This is a short document. It has two sentences."


@pytest.fixture
def long_text():
    # ~2000 chars — enough to produce multiple chunks at 512 char size
    para = "This paragraph contains some meaningful content about AI systems. " * 8
    return "\n\n".join([para] * 5)


# ── Basic splitting ────────────────────────

class TestChunkerBasic:

    def test_returns_list_of_chunks(self, chunker, short_text):
        result = chunker.split(short_text, file_path="test.txt")
        assert isinstance(result, list)
        assert all(isinstance(c, Chunk) for c in result)

    def test_chunks_have_text(self, chunker, short_text):
        result = chunker.split(short_text, file_path="test.txt")
        assert all(len(c.text) > 0 for c in result)

    def test_chunks_have_correct_index(self, chunker, long_text):
        result = chunker.split(long_text, file_path="test.txt")
        indices = [c.index for c in result]
        assert indices == list(range(len(result)))

    def test_chunks_have_char_count(self, chunker, long_text):
        result = chunker.split(long_text, file_path="test.txt")
        for chunk in result:
            assert chunk.char_count == len(chunk.text)

    def test_chunks_carry_file_path(self, chunker, short_text):
        result = chunker.split(short_text, file_path="/home/user/notes.md")
        assert all(c.file_path == "/home/user/notes.md" for c in result)

    def test_long_text_produces_multiple_chunks(self, chunker, long_text):
        result = chunker.split(long_text, file_path="long.txt")
        assert len(result) > 1


# ── Chunk size constraints ─────────────────

class TestChunkSizes:

    def test_no_chunk_exceeds_chunk_size_plus_overlap(self, chunker, long_text):
        result = chunker.split(long_text, file_path="test.txt")
        # Allow slight overshoot due to splitter boundary logic
        max_allowed = chunker.chunk_size + chunker.chunk_overlap + 20
        for chunk in result:
            assert chunk.char_count <= max_allowed, (
                f"Chunk {chunk.index} too large: {chunk.char_count} chars"
            )

    def test_no_whitespace_only_chunks(self, chunker, long_text):
        result = chunker.split(long_text, file_path="test.txt")
        assert all(c.text.strip() for c in result)


# ── Edge cases ─────────────────────────────

class TestChunkerEdgeCases:

    def test_empty_string_returns_empty_list(self, chunker):
        result = chunker.split("", file_path="empty.txt")
        assert result == []

    def test_whitespace_only_returns_empty_list(self, chunker):
        result = chunker.split("   \n\n   \t  ", file_path="blank.txt")
        assert result == []

    def test_single_sentence_returns_one_chunk(self, chunker):
        result = chunker.split("Just one sentence.", file_path="one.txt")
        assert len(result) == 1
        assert result[0].text == "Just one sentence."

    def test_accepts_string_file_path(self, chunker, short_text):
        result = chunker.split(short_text, file_path="notes.txt")
        assert result[0].file_path == "notes.txt"

    def test_accepts_path_object(self, chunker, short_text):
        from pathlib import Path
        p = Path("/tmp/notes.txt")
        result = chunker.split(short_text, file_path=p)
        # Compare against str(p) so this holds on Windows too (backslash sep).
        assert result[0].file_path == str(p)

    def test_no_file_path_defaults_to_empty_string(self, chunker, short_text):
        result = chunker.split(short_text)
        assert result[0].file_path == ""