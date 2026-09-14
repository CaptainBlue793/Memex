# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_manifest.py
#  storage/manifest.py analytics queries, and how
#  files with no extractable text are recorded
#  (ingestion/watcher.index_file).
# ─────────────────────────────────────────

from unittest.mock import MagicMock, patch

import pytest

from ingestion.watcher import index_file
from storage.manifest import Manifest
from storage.vector_store import VectorStore


@pytest.fixture
def manifest(tmp_path):
    m = Manifest(db_path=tmp_path / "manifest.db")
    m.init()
    return m


# ── Files with no text ─────────────────────

class TestEmptyFiles:

    @pytest.fixture
    def parts(self):
        chunker = MagicMock()
        chunker.split.return_value = []
        return MagicMock(spec=VectorStore), chunker, MagicMock()

    def test_recorded_so_the_next_scan_skips_them(self, manifest, parts, tmp_path):
        """A file with no text (e.g. a wordless photo) is read once, not every startup."""
        vector_store, chunker, embedder = parts
        blank = tmp_path / "blank.md"
        blank.write_text("   ", encoding="utf-8")

        assert index_file(blank, manifest, vector_store, chunker, embedder) == "empty"
        assert manifest.get_file(blank)["chunk_count"] == 0

        with patch("ingestion.watcher.parse_file") as parse:
            assert index_file(blank, manifest, vector_store, chunker, embedder) == "skipped"
        parse.assert_not_called()

    def test_emptied_file_drops_its_old_content(self, manifest, parts, tmp_path):
        vector_store, chunker, embedder = parts
        note = tmp_path / "note.md"
        note.write_text("", encoding="utf-8")
        file_id = manifest.upsert_file(note, "old-hash", 10, ".md", 1)
        manifest.upsert_chunks(file_id, ["old-1"], [10], texts=["stale raft notes"])

        assert index_file(note, manifest, vector_store, chunker, embedder) == "empty"

        vector_store.delete.assert_called_once_with(["old-1"])
        assert manifest.get_chroma_ids(note) == []
        assert manifest.keyword_search("raft", top_k=5) == []

    def test_excluded_from_counts_and_facets(self, manifest):
        manifest.upsert_file("/p/notes.md", "h1", 10, ".md", 3)
        manifest.upsert_file("/p/photo.png", "h2", 10, ".png", 0)

        assert manifest.stats()["total_files"] == 1
        assert manifest.distinct_extensions() == [(".md", 1)]
        assert len(manifest.distinct_folders()) == 1
        # ...but still tracked, so pruning and re-index can find it.
        assert len(manifest.all_indexed_paths()) == 2


# ── Query log ──────────────────────────────

class TestQueryLog:

    def test_round_trip(self, manifest):
        manifest.log_query(
            intent="content", latency_s=4.2, first_token_s=1.1, retrieval_s=0.6,
            chunks_used=8, top_score=0.91, filtered=True, model="qwen3:14b",
        )
        (row,) = manifest.query_log()
        assert row["intent"] == "content"
        assert row["latency_s"] == pytest.approx(4.2)
        assert row["filtered"] == 1
        assert row["asked_at"].endswith("+00:00")

    def test_optional_fields_default_to_null(self, manifest):
        manifest.log_query(intent="chitchat", latency_s=0.01)
        (row,) = manifest.query_log()
        assert row["first_token_s"] is None
        assert row["top_score"] is None
        assert row["chunks_used"] == 0

    def test_stores_no_question_text(self, manifest):
        manifest.log_query(intent="content", latency_s=1.0)
        assert "query" not in manifest.query_log()[0]

    def test_returns_latest_rows_oldest_first(self, manifest):
        for i in range(5):
            manifest.log_query(intent="content", latency_s=float(i))
        assert [r["latency_s"] for r in manifest.query_log(limit=3)] == [2.0, 3.0, 4.0]

    def test_init_is_idempotent_on_an_existing_db(self, manifest):
        """init() runs every startup against the user's existing manifest."""
        manifest.log_query(intent="content", latency_s=1.0)
        manifest.init()
        assert len(manifest.query_log()) == 1


# ── Index history ──────────────────────────

class TestIndexHistory:

    def _backdate(self, manifest, path, day):
        with manifest._conn() as conn:
            conn.execute(
                "UPDATE files SET indexed_at = ? WHERE file_path = ?",
                (f"{day}T09:00:00+00:00", path),
            )

    def test_growth_groups_by_first_indexed_day(self, manifest):
        manifest.upsert_file("/a.md", "h1", 10, ".md", 2)
        manifest.upsert_file("/b.md", "h2", 10, ".md", 3)
        manifest.upsert_file("/c.md", "h3", 10, ".md", 4)
        manifest.upsert_file("/blank.png", "h4", 10, ".png", 0)
        self._backdate(manifest, "/a.md", "2026-09-01")
        self._backdate(manifest, "/b.md", "2026-09-01")
        self._backdate(manifest, "/c.md", "2026-09-03")

        assert manifest.index_growth() == [
            {"day": "2026-09-01", "files": 2, "chunks": 5},
            {"day": "2026-09-03", "files": 1, "chunks": 4},
        ]

    def test_reindex_keeps_the_original_day(self, manifest):
        manifest.upsert_file("/a.md", "h1", 10, ".md", 2)
        self._backdate(manifest, "/a.md", "2026-01-15")
        manifest.upsert_file("/a.md", "h2", 10, ".md", 6)
        assert manifest.index_growth() == [{"day": "2026-01-15", "files": 1, "chunks": 6}]

    def test_composition_by_extension(self, manifest):
        manifest.upsert_file("/a.md", "h1", 100, ".md", 2)
        manifest.upsert_file("/b.md", "h2", 50, ".md", 2)
        manifest.upsert_file("/c.pdf", "h3", 900, ".pdf", 9)
        assert manifest.index_composition() == [
            {"extension": ".pdf", "files": 1, "chunks": 9, "bytes": 900},
            {"extension": ".md", "files": 2, "chunks": 4, "bytes": 150},
        ]

    def test_runs_oldest_first(self, manifest):
        first = manifest.start_run("startup")
        manifest.complete_run(first, 10, 4, 6, 0)
        manifest.start_run("manual")
        runs = manifest.index_runs()
        assert [r["trigger"] for r in runs] == ["startup", "manual"]
        assert runs[0]["files_indexed"] == 4
        assert runs[1]["status"] == "running"
