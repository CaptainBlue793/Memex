# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  ingestion/background.py
#  Runs indexing in its own thread, so the app can be used meanwhile.
# ─────────────────────────────────────────

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from ingestion import watcher
from ingestion.chunker import Chunker
from ingestion.embedder import Embedder
from storage.manifest import Manifest
from storage.vector_store import VectorStore
from utils.logger import get_logger

log = get_logger(__name__)


@dataclass(frozen=True)
class Progress:
    """How far the current run is. `total` is 0 while the folders are being listed."""
    running: bool = False
    done: int = 0
    total: int = 0


class BackgroundIndexer:
    """
    Indexes the watched folders in the background, one run at a time, and keeps
    watching them for changes.

    Closing Memex mid-run is safe: each file is saved as it's finished, and the
    next run carries on with the rest.

    Usage:
        indexer = BackgroundIndexer(manifest, vector_store, chunker, embedder)
        indexer.watch()
        indexer.start()
        indexer.progress            # Progress(running=True, done=40, total=100)
        with indexer.paused():      # leave the GPU to whoever needs it
            ...
        indexer.stop()              # before switching to another search model
    """

    def __init__(
        self,
        manifest: Manifest,
        vector_store: VectorStore,
        chunker: Chunker,
        embedder: Embedder,
    ):
        self.embedder = embedder
        self.progress = Progress()
        self.stopped = threading.Event()
        self._parts = (manifest, vector_store, chunker, embedder)
        self._observer = None
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._pauses = 0
        self._changed = threading.Condition()   # guards _pauses; notified by stop() too

    def watch(self) -> None:
        """Index files as they change, from now on."""
        self._observer = watcher.start_watcher(*self._parts, stopped=self.stopped)

    def start(self, force: bool = False, trigger: str = "startup") -> bool:
        """Start a run and return at once. False if one is already going."""
        with self._lock:
            if self.progress.running or self.stopped.is_set():
                return False
            self.progress = Progress(running=True)
            # A daemon, so that closing Memex doesn't wait for the run to end.
            self._thread = threading.Thread(
                target=self._run,
                args=(watcher.run_full_index, force, trigger),
                name="memex-indexer",
                daemon=True,
            )
            self._thread.start()
        return True

    def stop(self) -> None:
        """Stop for good, waiting for the file being indexed to finish."""
        self.stopped.set()
        with self._changed:
            self._changed.notify_all()
        if self._thread is not None:
            self._thread.join()
        if self._observer is not None:
            self._observer.stop()
            self._observer.join()
        # A change the watcher was already handling ends before this returns.
        with watcher.INDEX_LOCK:
            pass

    @contextmanager
    def paused(self) -> Iterator[None]:
        """Hold the run between files for the duration of a `with` block."""
        with self._changed:
            self._pauses += 1
        try:
            yield
        finally:
            with self._changed:
                self._pauses -= 1
                self._changed.notify_all()

    def _should_stop(self) -> bool:
        """Asked between files: waits out any pause first."""
        with self._changed:
            self._changed.wait_for(lambda: self.stopped.is_set() or not self._pauses)
        return self.stopped.is_set()

    def _on_progress(self, done: int, total: int) -> None:
        self.progress = Progress(running=True, done=done, total=total)

    def _run(self, run_full_index, force: bool, trigger: str) -> None:
        try:
            run_full_index(
                *self._parts,
                force=force,
                trigger=trigger,
                on_progress=self._on_progress,
                should_stop=self._should_stop,
            )
        except Exception as e:
            log.error(f"Background indexing failed: {e}")
        finally:
            self.progress = Progress(False, self.progress.done, self.progress.total)
