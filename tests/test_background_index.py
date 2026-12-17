# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_background_index.py
#  Indexing while the app is in use: progress, pausing, stopping part-way,
#  and not tripping over the file watcher or a question being asked.
#  Real files, manifest and vector store; only the embedding model is fake.
# ─────────────────────────────────────────

import os
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from ingestion import watcher
from ingestion.background import BackgroundIndexer
from ingestion.chunker import Chunk, Chunker
from ingestion.embedder import Embedder
from ingestion.watcher import index_file, run_full_index
from storage.manifest import Manifest
from storage.vector_store import VectorStore

WAIT = 20       # seconds before a stuck thread fails the test


class FakeEmbedder:
    def embed_chunks(self, chunks):
        return [[1.0, float(len(c.text))] for c in chunks]


@pytest.fixture
def notes(tmp_path, monkeypatch):
    """A watched folder with three notes, c.md being the newest."""
    folder = tmp_path / "notes"
    folder.mkdir()
    for age, name in ((300, "a.md"), (200, "b.md"), (100, "c.md")):
        _write(folder / name, f"text of {name}", age)
    monkeypatch.setattr(watcher, "_load_config", lambda: {"watch": {"directories": [str(folder)]}})
    return folder


def _write(path: Path, text: str, age: float = 0) -> None:
    path.write_text(text)
    os.utime(path, (time.time() - age,) * 2)


@pytest.fixture
def parts(tmp_path):
    manifest = Manifest(db_path=tmp_path / "manifest.db")
    manifest.init()
    return manifest, VectorStore(chroma_dir=tmp_path / "chroma"), Chunker(), FakeEmbedder()


def _names(manifest: Manifest) -> set[str]:
    return {Path(p).name for p in manifest.all_indexed_paths()}


def _wait_for(condition) -> None:
    deadline = time.time() + WAIT
    while not condition():
        assert time.time() < deadline, "timed out"
        time.sleep(0.01)


# ── One run ────────────────────────────────

class TestRun:

    def test_reports_progress(self, notes, parts):
        seen = []
        run_full_index(*parts, on_progress=lambda done, total: seen.append((done, total)))
        assert seen == [(0, 3), (1, 3), (2, 3), (3, 3)]

    def test_newest_text_first_and_images_last(self, notes, parts, monkeypatch):
        _write(notes / "photo.png", "", age=0)
        order = []
        monkeypatch.setattr(watcher, "is_supported", lambda p: True)
        monkeypatch.setattr(
            watcher, "index_file", lambda p, *a, **k: order.append(Path(p).name) or "indexed"
        )
        run_full_index(*parts)
        assert order == ["c.md", "b.md", "a.md", "photo.png"]

    def test_stopped_part_way_carries_on_next_time(self, notes, parts):
        manifest = parts[0]
        indexed = []
        run_full_index(
            *parts, on_progress=lambda done, total: indexed.append(done),
            should_stop=lambda: len(indexed) > 1,
        )
        assert _names(manifest) == {"c.md"}
        assert manifest.stats()["last_run_status"] == "interrupted"
        counters = run_full_index(*parts)
        assert (counters["indexed"], counters["skipped"]) == (2, 1)
        assert manifest.stats()["last_run_status"] == "completed"

    def test_stopping_never_removes_files(self, notes, parts):
        run_full_index(*parts)
        (notes / "a.md").unlink()
        run_full_index(*parts, should_stop=lambda: True)
        assert "a.md" in _names(parts[0])

    def test_file_added_during_the_run_is_kept(self, notes, parts):
        """The watcher indexes it after the folder was listed; it isn't stale."""
        def add_once(done, total):
            if done == 1:
                _write(notes / "new.md", "brand new")
                index_file(notes / "new.md", *parts)
        run_full_index(*parts, on_progress=add_once)
        assert _names(parts[0]) == {"a.md", "b.md", "c.md", "new.md"}

    def test_deleted_files_are_still_removed(self, notes, parts):
        run_full_index(*parts)
        (notes / "a.md").unlink()
        run_full_index(*parts)
        assert _names(parts[0]) == {"b.md", "c.md"}

    def test_files_deleted_during_the_run_are_removed_and_not_failures(self, notes, parts):
        def delete(done, total):
            if done == 1:                       # c.md is indexed, a.md isn't yet
                (notes / "c.md").unlink()
                (notes / "a.md").unlink()
        counters = run_full_index(*parts, on_progress=delete)
        assert _names(parts[0]) == {"b.md"}
        assert (counters["failed"], counters["skipped"]) == (0, 1)

    def test_drive_unplugged_during_the_run_keeps_its_index(self, notes, parts):
        run_full_index(*parts)
        away = notes.with_name("unplugged")
        run_full_index(
            *parts, on_progress=lambda done, total: done == 1 and notes.rename(away)
        )
        assert _names(parts[0]) == {"a.md", "b.md", "c.md"}

    def test_leftovers_of_a_run_killed_mid_file_are_cleared(self, notes, parts):
        """Killed after a file's vectors were stored but before they were recorded."""
        manifest, store, *_ = parts
        run_full_index(*parts)
        ids = [f"orphan-{i}" for i in range(2500)]      # more than one batch
        store.upsert(ids, [[1.0, 2.0]] * 2500, ["old text"] * 2500, [{"file_path": "x"}] * 2500)
        run_full_index(*parts)
        assert store.count() == 3
        assert store.all_ids() == manifest.all_chroma_ids()

    @pytest.mark.parametrize("step", ["upsert_file", "upsert_chunks"])
    @pytest.mark.parametrize("text", ["changed text", ""])
    def test_killed_while_saving_a_file_redoes_that_file(self, notes, parts, monkeypatch, step, text):
        manifest, store, *_ = parts
        run_full_index(*parts)
        _write(notes / "a.md", text)
        real = getattr(Manifest, step)

        def killed_right_after(self, *args, **kwargs):
            if step == "upsert_file":
                real(self, *args, **kwargs)
            raise KeyboardInterrupt

        with monkeypatch.context() as m:
            m.setattr(Manifest, step, killed_right_after)
            with pytest.raises(KeyboardInterrupt):
                index_file(notes / "a.md", *parts)
        run_full_index(*parts)
        assert store.all_ids() == manifest.all_chroma_ids()
        assert store.count() == (3 if text else 2)
        documents = {d["document"] for d in store.get_by_ids(list(store.all_ids())).values()}
        assert "text of a.md" not in documents
        assert not text or text in documents

    def test_file_whose_vectors_are_missing_is_redone(self, notes, parts):
        manifest, store, *_ = parts
        run_full_index(*parts)
        store.delete(manifest.get_chroma_ids(notes / "a.md"))
        assert run_full_index(*parts)["indexed"] == 1
        assert store.all_ids() == manifest.all_chroma_ids()
        assert store.count() == 3

    def test_crash_is_recorded(self, notes, parts):
        def boom(done, total):
            raise RuntimeError("boom")
        with pytest.raises(RuntimeError):
            run_full_index(*parts, on_progress=boom)
        assert parts[0].stats()["last_run_status"] == "failed"

    def test_same_file_twice_at_once_is_stored_once(self, notes, parts):
        manifest, store, chunker, _ = parts
        embedder = MagicMock()
        embedder.embed_chunks.side_effect = lambda c: time.sleep(0.2) or [[1.0, 2.0]] * len(c)
        threads = [
            threading.Thread(target=index_file, args=(notes / "a.md", manifest, store, chunker, embedder))
            for _ in range(2)
        ]
        [t.start() for t in threads]
        [t.join(WAIT) for t in threads]
        assert store.count() == 1


# ── What the manifest remembers ────────────

class TestManifest:

    def test_run_cut_off_by_closing_memex_is_not_left_running(self, parts):
        manifest = parts[0]
        manifest.start_run()
        manifest.complete_run(manifest.start_run(), 1, 1, 0, 0)
        assert [r["status"] for r in manifest.index_runs()] == ["interrupted", "completed"]

    def test_complete_only_after_a_finished_run(self, parts):
        manifest = parts[0]
        assert not manifest.index_complete()
        run = manifest.start_run()
        assert not manifest.index_complete()
        manifest.complete_run(run, 1, 1, 0, 0)
        assert manifest.index_complete()

    def test_lost_vectors_are_rebuilt_even_if_interrupted(self, notes, parts):
        """Changing the search model empties the vector store. Files are unchanged,
        so without this a run cut short would leave the rest unsearchable."""
        manifest, store, *_ = parts
        run_full_index(*parts)
        manifest.forget_vectors()
        store.reset()
        assert not manifest.index_complete()
        steps = []
        run_full_index(*parts, on_progress=lambda *a: steps.append(a), should_stop=lambda: len(steps) > 1)
        assert store.count() == 1
        run_full_index(*parts)
        assert store.count() == 3
        assert manifest.index_complete()


# ── The background worker ──────────────────

class TestBackgroundIndexer:

    @pytest.fixture
    def gate(self, monkeypatch):
        """Replaces index_file with one that waits for `gate.set()`."""
        event = threading.Event()
        monkeypatch.setattr(watcher, "index_file", lambda *a, **k: event.wait(WAIT) and "indexed")
        yield event
        event.set()

    @pytest.fixture
    def indexer(self, parts):
        made = BackgroundIndexer(*parts)
        yield made
        made.stop()

    def test_returns_at_once_and_finishes(self, notes, parts, indexer, gate):
        assert indexer.start()
        _wait_for(lambda: indexer.progress.total == 3)
        assert indexer.progress.running
        gate.set()
        _wait_for(lambda: not indexer.progress.running)
        assert indexer.progress.done == 3

    def test_only_one_run_at_a_time(self, notes, indexer, gate):
        assert indexer.start()
        assert not indexer.start()

    def test_can_run_again_and_force(self, notes, parts, indexer):
        indexer.start()
        _wait_for(lambda: not indexer.progress.running)
        assert indexer.start(force=True, trigger="manual")
        _wait_for(lambda: not indexer.progress.running)
        last = parts[0].index_runs()[-1]
        assert (last["trigger"], last["files_indexed"]) == ("manual", 3)

    def test_waits_while_an_answer_is_written(self, notes, parts, indexer):
        with indexer.paused():
            indexer.start()
            time.sleep(0.5)
            assert parts[1].count() == 0
        _wait_for(lambda: not indexer.progress.running)
        assert parts[1].count() == 3

    def test_stop_ends_a_paused_run(self, notes, indexer):
        with indexer.paused():
            indexer.start()
            indexer.stop()
        assert not indexer.progress.running

    def test_watcher_stops_indexing_too(self, notes, parts, indexer):
        """After a model change, a late event must not add the old model's vectors."""
        handler = watcher.MemexEventHandler(*parts, debounce_seconds=0, stopped=indexer.stopped)
        indexer.stop()
        handler.on_modified(MagicMock(is_directory=False, src_path=str(notes / "a.md")))
        time.sleep(0.3)
        assert parts[1].count() == 0

    def test_survives_a_crash(self, notes, indexer, monkeypatch):
        monkeypatch.setattr(watcher, "_iter_index_files", MagicMock(side_effect=RuntimeError("boom")))
        indexer.start()
        _wait_for(lambda: not indexer.progress.running)
        monkeypatch.undo()


# ── Sharing the embedding model ────────────

class TestSharedEmbedder:

    def test_question_gets_in_between_batches_and_never_overlaps(self):
        calls, busy = [], threading.Lock()

        class Model:
            def encode(self, texts, **kwargs):
                assert busy.acquire(blocking=False), "model used by two threads at once"
                calls.append(texts[0])
                time.sleep(0.02)
                busy.release()
                return np.ones((len(texts), 2))

        embedder = Embedder.__new__(Embedder)
        embedder._model, embedder.batch_size, embedder.normalize = Model(), 1, False
        embedder._init_sharing()
        chunks = [Chunk(text=f"c{i}", index=i, char_count=2, file_path="a") for i in range(200)]
        result = []
        big_file = threading.Thread(target=lambda: result.extend(embedder.embed_chunks(chunks)))
        big_file.start()
        _wait_for(lambda: calls)
        embedder.embed_query("question")
        position = calls.index("question")
        big_file.join(WAIT)
        assert position < len(calls) - 1
        assert len(result) == 200
