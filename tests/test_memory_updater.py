# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_memory_updater.py
#  Unit tests for agents/memory_updater.py.
#  index_file / remove_file are faked; the manifest
#  is a real SQLite file so path bookkeeping is real.
# ─────────────────────────────────────────

from unittest.mock import MagicMock, patch

import pytest

from agents.memory_updater import MemoryUpdater
from storage.manifest import Manifest
from storage.vector_store import VectorStore


@pytest.fixture
def manifest(tmp_path):
    m = Manifest(db_path=tmp_path / "manifest.db")
    m.init()
    return m


@pytest.fixture
def updater(manifest):
    vector_store = MagicMock(spec=VectorStore)
    vector_store.count.return_value = 42
    return MemoryUpdater(manifest, vector_store, chunker=MagicMock(), embedder=MagicMock())


@pytest.fixture
def index_file():
    with patch("agents.memory_updater.index_file", return_value="indexed") as fake:
        yield fake


@pytest.fixture
def remove_file():
    with patch("agents.memory_updater.remove_file") as fake:
        yield fake


# ── Change / delete / move ─────────────────

class TestFileEvents:

    def test_changed_file_is_indexed(self, updater, index_file, tmp_path):
        note = tmp_path / "note.md"
        assert updater.on_file_changed(str(note)) == "indexed"
        assert index_file.call_args.kwargs["file_path"] == note

    def test_changed_unsupported_file_is_ignored(self, updater, index_file):
        assert updater.on_file_changed("/tmp/archive.zip") == "unsupported"
        index_file.assert_not_called()

    def test_status_passes_through(self, updater, index_file, tmp_path):
        index_file.return_value = "skipped"
        assert updater.on_file_changed(tmp_path / "note.md") == "skipped"

    def test_deleted_file_is_removed(self, updater, remove_file, tmp_path):
        updater.on_file_deleted(tmp_path / "old.md")
        assert remove_file.call_args.kwargs["file_path"] == tmp_path / "old.md"

    def test_move_removes_source_and_indexes_destination(
        self, updater, index_file, remove_file, tmp_path
    ):
        updater.on_file_moved(tmp_path / "a.md", tmp_path / "b.md")
        assert remove_file.call_args.kwargs["file_path"] == tmp_path / "a.md"
        assert index_file.call_args.kwargs["file_path"] == tmp_path / "b.md"

    def test_move_to_unsupported_name_only_removes(
        self, updater, index_file, remove_file, tmp_path
    ):
        """Renaming notes.md → notes.md.bak drops it from the index without re-adding it."""
        updater.on_file_moved(tmp_path / "notes.md", tmp_path / "notes.md.bak")
        remove_file.assert_called_once()
        index_file.assert_not_called()


# ── Bulk re-index ──────────────────────────

class TestReindexAll:

    def _track(self, manifest, *paths):
        for i, p in enumerate(paths):
            manifest.upsert_file(p, f"h{i}", 1, p.suffix, 1)

    def test_counts_each_status(self, updater, manifest, index_file, tmp_path):
        paths = [tmp_path / n for n in ("a.md", "b.md", "c.md", "d.png")]
        for p in paths:
            p.write_text("x", encoding="utf-8")
        self._track(manifest, *paths)
        index_file.side_effect = ["indexed", "failed", "skipped", "empty"]

        assert updater.reindex_all() == {"indexed": 1, "empty": 1, "skipped": 1, "failed": 1}

    def test_force_is_forwarded(self, updater, manifest, index_file, tmp_path):
        note = tmp_path / "a.md"
        note.write_text("x", encoding="utf-8")
        self._track(manifest, note)
        updater.reindex_all(force=True)
        assert index_file.call_args.kwargs["force"] is True

    def test_vanished_files_are_removed_not_indexed(
        self, updater, manifest, index_file, remove_file, tmp_path
    ):
        present, gone = tmp_path / "here.md", tmp_path / "gone.md"
        present.write_text("x", encoding="utf-8")
        self._track(manifest, present, gone)

        counters = updater.reindex_all()

        assert [c.kwargs["file_path"] for c in index_file.call_args_list] == [present]
        assert remove_file.call_args.kwargs["file_path"] == gone
        assert counters["indexed"] == 1

    def test_empty_manifest(self, updater, index_file):
        assert updater.reindex_all() == {"indexed": 0, "empty": 0, "skipped": 0, "failed": 0}
        index_file.assert_not_called()


# ── Health check ───────────────────────────

class TestHealthCheck:

    def test_healthy_when_every_file_exists(self, updater, manifest, tmp_path):
        note = tmp_path / "a.md"
        note.write_text("x", encoding="utf-8")
        manifest.upsert_file(note, "h", 1, ".md", 1)

        report = updater.health_check()

        assert report == {
            "manifest_files": 1,
            "vector_chunks": 42,
            "orphaned_files": 0,
            "orphaned_paths": [],
            "status": "healthy",
        }

    def test_orphans_flag_cleanup(self, updater, manifest, tmp_path):
        manifest.upsert_file(tmp_path / "gone.md", "h", 1, ".md", 1)
        report = updater.health_check()
        assert report["status"] == "needs_cleanup"
        assert report["orphaned_paths"] == [str(tmp_path / "gone.md")]
