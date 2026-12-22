# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  ingestion/watcher.py
#  This is the HEART OF THE INGESTION LAYER
#  Orchestrates the full ingestion pipeline: PARSE → CHUNK → EMBED → STORE
#  Runs an initial full index on startup, then watches directories for file changes via watchdog.
# ─────────────────────────────────────────

import fnmatch
import functools
import os
import uuid
from collections.abc import Callable
from pathlib import Path
from threading import Event, Lock, RLock, Timer

import yaml
from watchdog.events import FileSystemEventHandler, FileSystemEvent
from watchdog.observers import Observer
from watchdog.observers.api import BaseObserver

from ingestion.parser import parse_file
from ingestion.chunker import Chunker
from ingestion.embedder import Embedder
from storage.manifest import Manifest
from storage.vector_store import VectorStore
from utils.file_hash import hash_file
from utils.file_types import ParserStrategy, get_parser_strategy, is_supported
from utils.logger import get_logger
from utils.paths import load_user_settings, memex_home, settings_file

log = get_logger(__name__)


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _load_config() -> dict:
    """
    config.yaml, with the folders to index taken from the user's settings.yaml
    (MEMEX_HOME) when there is one. Only watch.directories is overlaid.
    """
    config_path = PROJECT_ROOT / "config.yaml"
    cfg = {}
    if config_path.exists():
        with open(config_path) as f:
            cfg = yaml.safe_load(f) or {}

    path = settings_file()
    if path is not None and path.exists():
        dirs = _user_watch_dirs(load_user_settings())
        if dirs is None:
            # The user was told Memex reads only the folders they chose, so a
            # broken file must not widen that to config.yaml's whole profile.
            # Reading nothing new also prunes nothing: no root is scanned.
            log.warning(f"{path} lists no folders under watch.directories — "
                        "reading no new folders until it is fixed")
            dirs = []
        cfg.setdefault("watch", {})["directories"] = dirs
    return cfg


def _user_watch_dirs(settings: dict) -> list[str] | None:
    """The folders settings.yaml names, or None if it names none usable."""
    watch = settings.get("watch")
    dirs = watch.get("directories") if isinstance(watch, dict) else None
    if isinstance(dirs, str):
        dirs = [dirs]                      # one folder written as text, not a list
    if not isinstance(dirs, list):
        return None
    dirs = [d for d in dirs if isinstance(d, str) and d.strip()]
    return dirs or None


def expand_path(path_str: str) -> str:
    """
    Resolve a configured path so config.yaml stays machine-independent.

    Expands `~` (home) and environment variables (`$HOME`, `%USERPROFILE%`),
    then normalises to forward slashes to match how globs are written.
    """
    expanded = os.path.expanduser(os.path.expandvars(str(path_str)))
    return expanded.replace("\\", "/")


def _watch_dirs(cfg: dict) -> list[str]:
    """
    Expanded watch roots from config, skipping empty entries.

    The skip matters: an unquoted `~` in YAML parses as null, and without this
    guard it would expand to the literal string "None" and silently index
    nothing.
    """
    raw = cfg.get("watch", {}).get("directories", []) or []
    return [expand_path(d) for d in raw if d]


def watched_roots() -> list[Path]:
    """The folders Memex reads, as configured now (settings.yaml, else config.yaml)."""
    return [Path(d) for d in _watch_dirs(_load_config())]


# ── Traversal exclusion helpers ────────────
#
# These make a broad scan (e.g. the whole user profile) fast and safe:
#   • prune whole directories by name so we never descend into them
#   • skip junctions/symlinks so a reparse-point loop can't hang the walk
#   • skip cloud-only (dehydrated) OneDrive placeholders so hashing them
#     doesn't silently force a download of the file

# Windows FILE_ATTRIBUTE_* bits (harmless/no-ops on other platforms).
_ATTR_REPARSE_POINT = 0x0000_0400          # junction or symlink
_ATTR_RECALL_ON_DATA_ACCESS = 0x0040_0000  # OneDrive "online-only" placeholder

# Fallback dir names if config omits exclude_dirs (keeps a broad scan sane).
_DEFAULT_EXCLUDE_DIRS = {
    "AppData", "Application Data", "anaconda3", ".conda", ".cache",
    ".venv", "venv", "node_modules", "site-packages", "__pycache__",
    ".git", "$Recycle.Bin", "Temp", ".ssh", ".aws",
}


def get_exclusions(cfg: dict) -> tuple[list[str], set[str]]:
    """
    Return (file/path globs, directory-name set) from config.

    Globs are expanded via `expand_path` so `~`-based entries work on any
    machine. Memex's own project directory is always excluded — indexing our
    own source pollutes retrieval with chunks about "indexing" and "chunks",
    and deriving it here means no user has to hardcode their install path.
    """
    watch = cfg.get("watch", {})
    globs = [expand_path(g) for g in (watch.get("exclude", []) or [])]
    globs.append(f"{expand_path(str(PROJECT_ROOT))}/**")
    # The data folder too: on Linux it sits under ~/.local/share, which
    # exclude_dirs doesn't catch the way it catches Windows' AppData.
    home = memex_home()
    if home is not None:
        globs.append(f"{expand_path(str(home))}/**")
    dir_names = set(watch.get("exclude_dirs", []) or []) or set(_DEFAULT_EXCLUDE_DIRS)
    return globs, dir_names


def _matches_any_glob(path_str: str, globs: list[str]) -> bool:
    norm = path_str.replace("\\", "/")
    return any(fnmatch.fnmatch(norm, pattern) for pattern in globs)


def _is_reparse_or_cloud(full_path: str) -> bool:
    """True for junctions/symlinks (loop risk) and cloud-only files (download risk)."""
    try:
        attrs = os.stat(full_path, follow_symlinks=False).st_file_attributes  # type: ignore[attr-defined]
        return bool(attrs & (_ATTR_REPARSE_POINT | _ATTR_RECALL_ON_DATA_ACCESS))
    except (OSError, AttributeError):
        # Non-Windows or unreadable — fall back to a plain symlink check.
        return os.path.islink(full_path)


def should_track_path(path: str | Path, globs: list[str], dir_names: set[str]) -> bool:
    """
    Whether a path is one Memex indexes at all, judged from the path alone.

    Touches no filesystem state, so it stays valid for paths that are already
    gone — deletions and move sources, where the on-disk attribute checks in
    `should_index_path` have nothing left to inspect.
    """
    p = Path(path)
    if not is_supported(p):
        return False
    if set(p.parts) & dir_names:
        return False
    if _matches_any_glob(str(p), globs):
        return False
    return True


def should_index_path(path: str | Path, globs: list[str], dir_names: set[str]) -> bool:
    """Whether a single path should be indexed (used by the live watcher)."""
    if not should_track_path(path, globs, dir_names):
        return False
    return not _is_reparse_or_cloud(str(Path(path)))


def _iter_index_files(root: Path, globs: list[str], dir_names: set[str]):
    """
    Walk `root` top-down, pruning excluded/risky directories in place so we
    never enter them, and yield only supported, non-excluded, locally-present
    files.
    """
    def _on_error(err: OSError) -> None:
        log.debug(f"walk skipped (unreadable): {err}")

    for dirpath, dirnames, filenames in os.walk(str(root), topdown=True, onerror=_on_error):
        kept = []
        for d in dirnames:
            if d in dir_names:
                continue
            full = os.path.join(dirpath, d)
            if _is_reparse_or_cloud(full) or _matches_any_glob(full, globs):
                continue
            kept.append(d)
        dirnames[:] = kept  # in-place prune tells os.walk not to descend

        for f in filenames:
            full = os.path.join(dirpath, f)
            p = Path(full)
            if not is_supported(p):
                continue
            if _matches_any_glob(full, globs):
                continue
            if _is_reparse_or_cloud(full):
                continue
            yield p


# ── Core indexing function ─────────────────

# Held while a file is added to or removed from the index. The full scan and the
# watcher run in different threads; indexing the same file in both at once would
# store it twice.
INDEX_LOCK = RLock()


def _one_at_a_time(function):
    @functools.wraps(function)
    def locked(*args, **kwargs):
        with INDEX_LOCK:
            return function(*args, **kwargs)
    return locked


@_one_at_a_time
def index_file(
    file_path: str | Path,
    manifest: Manifest,
    vector_store: VectorStore,
    chunker: Chunker,
    embedder: Embedder,
    force: bool = False,
) -> str:
    """
    Run the full ingestion pipeline for a single file.

    Steps:
        1. Hash the file — skip if unchanged (unless force=True)
        2. Parse text from the file
        3. Split text into chunks
        4. Embed chunks into vectors
        5. Delete old vectors for this file (if re-indexing)
        6. Upsert new vectors into ChromaDB
        7. Update the manifest

    Args:
        file_path:    Path to the file to index.
        manifest:     Manifest instance.
        vector_store: VectorStore instance.
        chunker:      Chunker instance.
        embedder:     Embedder instance.
        force:        If True, re-index even if the file hash hasn't changed.

    Returns:
        Status string: 'indexed' | 'empty' | 'skipped' | 'failed' | 'unsupported'
        ('empty' = read successfully but held no text, e.g. a photo with no words)
    """
    path = Path(file_path)

    # 1. Check if file type is supported before hashing/parsing
    if not is_supported(path):
        log.debug(f"Unsupported type — skipping: {path.name}")
        return "unsupported"

    # 2. Hash the file to detect changes
    file_hash = hash_file(path)
    if file_hash is None:
        log.warning(f"Could not hash file — skipping: {path.name}")
        return "failed"

    # 3. Skip if unchanged (unless force=True)
    if not force and not manifest.has_changed(path, file_hash):
        log.debug(f"Unchanged — skipping: {path.name}")
        return "skipped"

    log.info(f"Indexing: {path.name}")

    try:
        # 4. Parse text from the file
        text = parse_file(path)
        chunks = chunker.split(text, file_path=path) if text.strip() else []

        # 5. No text → remember that, so the file isn't re-read next startup.
        if not chunks:
            _record_without_text(path, file_hash, manifest, vector_store)
            log.debug(f"No text extracted: {path.name}")
            return "empty"

        # 6. Embed chunks into vectors
        embeddings = embedder.embed_chunks(chunks)

        # 7. Capture old vector IDs (deleted LAST, see below) and mint new ones.
        #    New chunks get fresh UUIDs, so they never collide with the old ones.
        old_ids = manifest.get_chroma_ids(path)
        chroma_ids = [str(uuid.uuid4()) for _ in chunks]

        # 8. Prepare metadata + documents for each chunk.
        extension = path.suffix.lower()
        metadatas = [
            {
                "file_path": str(path),
                "file_name": path.name,
                "extension": extension,
                "chunk_index": chunk.index,
                "char_count": chunk.char_count,
            }
            for chunk in chunks
        ]
        documents = [chunk.text for chunk in chunks]

        # 9. Upsert NEW vectors first. Ordering matters for crash-safety:
        #    upsert → update manifest → delete old. If any step fails the manifest
        #    is never left pointing at vectors that no longer exist. The worst case
        #    is a few orphaned old vectors (harmless; cleaned up by health check),
        #    never lost data — because Chroma + SQLite can't share a transaction.
        vector_store.upsert(
            ids=chroma_ids,
            embeddings=embeddings,
            documents=documents,
            metadatas=metadatas,
        )

        # 10. Update the manifest to point at the new vectors. The hash, which
        #     marks the file as done, is only set along with its chunks.
        file_id = manifest.upsert_file(
            file_path=path,
            file_hash="",
            file_size_bytes=path.stat().st_size,
            extension=extension,
            chunk_count=len(chunks),
        )

        char_counts = [chunk.char_count for chunk in chunks]
        manifest.upsert_chunks(
            file_id=file_id,
            chroma_ids=chroma_ids,
            char_counts=char_counts,
            texts=documents,   # populates the FTS/BM25 keyword index
            file_hash=file_hash,
        )

        # 11. Now that the manifest is consistent, delete the old vectors.
        if old_ids:
            vector_store.delete(old_ids)

        log.info(f"Indexed {path.name} — {len(chunks)} chunks")
        return "indexed"

    except Exception as e:
        log.error(f"Failed to index {path.name}: {e}")
        return "failed"


def _record_without_text(
    path: Path,
    file_hash: str,
    manifest: Manifest,
    vector_store: VectorStore,
) -> None:
    """
    Record a file that yielded no text as indexed with zero chunks.

    Unrecorded, it would look new on every startup and be parsed again — cheap
    for an empty .txt, but with OCR it means re-reading every wordless photo in
    the profile each launch. The stored hash makes it 'skipped' until the file
    changes. If it previously had text (a note that was emptied), its old
    vectors and keyword rows are dropped so stale content stops matching.

    "No text" also covers a parser that failed quietly; "Re-index files" in the
    sidebar forces those to be read again.
    """
    old_ids = manifest.get_chroma_ids(path)
    file_id = manifest.upsert_file(
        file_path=path,
        file_hash="",
        file_size_bytes=path.stat().st_size,
        extension=path.suffix.lower(),
        chunk_count=0,
    )
    manifest.upsert_chunks(
        file_id=file_id, chroma_ids=[], char_counts=[], texts=[], file_hash=file_hash
    )
    if old_ids:
        vector_store.delete(old_ids)


@_one_at_a_time
def remove_file(
    file_path: str | Path,
    manifest: Manifest,
    vector_store: VectorStore,
) -> None:
    """
    Remove a deleted file's vectors and manifest entry.

    Called by the watcher when a file is deleted from disk.
    """
    path = Path(file_path)

    # Never indexed → nothing to remove. Worth an explicit check rather than
    # letting the DELETEs below run as no-ops: an unconditional manifest write
    # dirties the SQLite WAL, and WAL churn is itself a filesystem event the
    # watcher sees, which is how a stray delete can feed itself.
    if manifest.get_file(path) is None:
        log.debug(f"Not in index, nothing to remove: {path.name}")
        return

    chroma_ids = manifest.get_chroma_ids(path)
    try:
        vector_store.delete_by_file(str(path), chroma_ids)
    except Exception as e:
        log.error(f"Failed to delete vectors for {path.name}: {e} — skipping manifest deletion to avoid desync")
        return
    manifest.delete_file(path)
    log.info(f"Removed from index: {path.name}")


# ChromaDB limits how many ids one call may delete.
_DELETE_BATCH = 1000


@_one_at_a_time
def _repair(manifest: Manifest, vector_store: VectorStore) -> None:
    """
    Make the manifest and the vector store agree. Closing Memex in the middle of
    a file can leave a difference, because they can't share a transaction.

    Files with missing vectors are indexed again. Vectors the manifest doesn't
    know are deleted: nothing else would ever remove them, so their text would
    keep turning up in answers even after the file is gone.
    """
    stored, recorded = vector_store.all_ids(), manifest.all_chroma_ids()
    manifest.redo_files_of(list(recorded - stored))
    orphans = list(stored - recorded)
    for start in range(0, len(orphans), _DELETE_BATCH):
        vector_store.delete(orphans[start:start + _DELETE_BATCH])
    if orphans:
        log.info(f"Removed {len(orphans)} leftover chunk(s) of an interrupted run")


# ── Full index scan ────────────────────────

def _most_useful_first(path: Path) -> tuple[bool, float]:
    """
    Sort key: text before images, newest first. Reading an image takes far longer
    than reading a note, and questions can be asked while the scan is running.
    """
    try:
        modified = path.stat().st_mtime
    except OSError:
        modified = 0.0
    return get_parser_strategy(path) is ParserStrategy.IMAGE, -modified


def run_full_index(
    manifest: Manifest,
    vector_store: VectorStore,
    chunker: Chunker,
    embedder: Embedder,
    force: bool = False,
    trigger: str = "startup",
    on_progress: Callable[[int, int], None] = lambda done, total: None,
    should_stop: Callable[[], bool] = lambda: False,
) -> dict:
    """
    Scan all watched directories and index new or changed files.

    Skips files whose hash matches the manifest (unchanged).
    Removes manifest entries for files that no longer exist on disk.

    Args:
        force:       If True, re-embed every file even if its hash is unchanged.
        trigger:     What started the run, for the run history.
        on_progress: Called with (files done, files in total).
        should_stop: Asked before every file. A stopped run keeps what it has
                     done; the next one skips those files and does the rest.

    Returns:
        Dict with counts: scanned, indexed, empty, skipped, failed.
    """
    counters = {"scanned": 0, "indexed": 0, "empty": 0, "skipped": 0, "failed": 0}
    run_id = manifest.start_run(trigger=trigger)
    status = "failed"
    try:
        finished = _scan(
            manifest, vector_store, chunker, embedder, force, on_progress, should_stop, counters
        )
        status = "completed" if finished else "interrupted"
    finally:
        # The run table has no "empty" column; a file with no text produced nothing
        # to search, so it's recorded alongside the skips rather than as a failure.
        manifest.complete_run(
            run_id=run_id,
            files_scanned=counters["scanned"],
            files_indexed=counters["indexed"],
            files_skipped=counters["skipped"] + counters["empty"],
            files_failed=counters["failed"],
            status=status,
        )

    log.info(
        f"Full index {status} — "
        f"scanned={counters['scanned']} "
        f"indexed={counters['indexed']} "
        f"empty={counters['empty']} "
        f"skipped={counters['skipped']} "
        f"failed={counters['failed']}"
    )
    return counters


def _scan(
    manifest: Manifest,
    vector_store: VectorStore,
    chunker: Chunker,
    embedder: Embedder,
    force: bool,
    on_progress: Callable[[int, int], None],
    should_stop: Callable[[], bool],
    counters: dict[str, int],
) -> bool:
    """The work of `run_full_index`. False if it was stopped part-way."""
    cfg = _load_config()
    watch_dirs = _watch_dirs(cfg)
    _repair(manifest, vector_store)

    # Taken before the folders are listed: the watcher may index a new file while
    # the scan runs, and that file mustn't look stale for missing from the list.
    indexed_before = set(manifest.all_indexed_paths())

    # Load exclusion rules (file globs + directory names pruned during the walk)
    exclude_globs, exclude_dir_names = get_exclusions(cfg)

    # Collect all files to scan. Track which roots we actually scanned so a
    # missing/offline root (e.g. an unplugged drive or a cloud-only OneDrive
    # folder) does NOT make its files look "deleted" during pruning below.
    all_files: list[Path] = []
    scanned_roots: list[str] = []
    for directory in watch_dirs:
        dir_path = Path(directory)
        if not dir_path.exists():
            log.warning(f"Watch directory not found — skipping (won't prune it): {dir_path}")
            continue

        scanned_roots.append(str(dir_path))
        for path in _iter_index_files(dir_path, exclude_globs, exclude_dir_names):
            if should_stop():
                return False
            all_files.append(path)

    log.info(f"Full index scan: {len(all_files)} supported files found")
    all_files.sort(key=_most_useful_first)
    on_progress(0, len(all_files))

    for done, file_path in enumerate(all_files, start=1):
        if should_stop():
            return False
        counters["scanned"] += 1
        if not file_path.exists():
            status = "skipped"      # deleted since it was listed, not a failure
        else:
            status = index_file(
                file_path,
                manifest,
                vector_store,
                chunker,
                embedder,
                force=force,
            )
        if status in counters:
            counters[status] += 1
        on_progress(done, len(all_files))

    # Prune stale manifest entries: files that weren't listed (deleted or excluded
    # since the last run), and files deleted while this run was going on. But ONLY
    # for entries that live under a root we scanned this run and that is still
    # there. Otherwise a temporarily-unavailable root would wipe its whole index.
    unlisted = indexed_before - {str(p) for p in all_files}
    available_roots = [root for root in scanned_roots if Path(root).exists()]
    for stale_path in manifest.all_indexed_paths():
        if stale_path not in unlisted and Path(stale_path).exists():
            continue
        under_available_root = any(
            stale_path == root or stale_path.startswith(root + os.sep)
            for root in available_roots
        )
        if not under_available_root:
            log.debug(f"Skipping prune (root not scanned or gone): {stale_path}")
            continue
        remove_file(stale_path, manifest, vector_store)
        log.info(f"Pruned stale entry: {Path(stale_path).name}")
    return True


# ── Watchdog event handler ─────────────────

class MemexEventHandler(FileSystemEventHandler):
    """
    Handles filesystem events from watchdog.
    Debounces rapid changes and routes to index_file / remove_file.
    """

    def __init__(
        self,
        manifest: Manifest,
        vector_store: VectorStore,
        chunker: Chunker,
        embedder: Embedder,
        debounce_seconds: float = 2.0,
        exclude_globs: list[str] | None = None,
        exclude_dir_names: set[str] | None = None,
        stopped: Event | None = None,
    ):
        super().__init__()
        self.stopped = stopped or Event()     # once set, pending events are dropped
        self.manifest = manifest
        self.vector_store = vector_store
        self.chunker = chunker
        self.embedder = embedder
        self.debounce = debounce_seconds
        self.exclude_globs = exclude_globs or []
        self.exclude_dir_names = exclude_dir_names or set()
        self._timers: dict[str, Timer] = {}   # path → pending trailing-edge timer
        self._lock = Lock()

    def _should_track(self, path: str) -> bool:
        """
        Path-only variant of `_should_index`, for paths that no longer exist.

        Deletes and move sources must be filtered too: without this, excluded
        paths still reached `remove_file`. Memex's own `data/` dir made that
        self-sustaining — SQLite constantly creates and deletes
        `manifest.db-wal`/`-shm`, each delete wrote to the manifest, and each
        write produced more WAL churn and another delete event.
        """
        return should_track_path(path, self.exclude_globs, self.exclude_dir_names)

    def _should_index(self, path: str) -> bool:
        """Apply the same exclusion rules as the full scan to live events, so
        the watcher never indexes something the scan would have skipped."""
        return should_index_path(path, self.exclude_globs, self.exclude_dir_names)

    def _debounce(self, path: str, action) -> None:
        """
        Trailing-edge debounce: (re)start a timer for `path` and only run
        `action` once events have stopped arriving for `debounce` seconds.

        This is the correct behaviour for file writes — an editor may emit a
        burst of modify events while a large file is still being written. We
        want to act on the FINAL, settled state, not the first (possibly
        partial or locked) event.
        """
        with self._lock:
            existing = self._timers.get(path)
            if existing is not None:
                existing.cancel()
            timer = Timer(self.debounce, self._fire, args=(path, action))
            self._timers[path] = timer
            timer.start()

    def _fire(self, path: str, action) -> None:
        with self._lock:
            self._timers.pop(path, None)
        try:
            with INDEX_LOCK:
                if not self.stopped.is_set():
                    action()
        except Exception as e:
            log.error(f"Watcher — debounced action failed for {Path(path).name}: {e}")

    def _cancel_pending(self, path: str) -> None:
        """Drop any queued re-index for a path (e.g. it was just deleted)."""
        with self._lock:
            timer = self._timers.pop(path, None)
        if timer is not None:
            timer.cancel()

    def on_created(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        if not self._should_index(event.src_path):
            return
        src = event.src_path
        log.info(f"Watcher — new file: {Path(src).name}")
        self._debounce(
            src,
            lambda: index_file(
                src, self.manifest, self.vector_store, self.chunker, self.embedder
            ),
        )

    def on_modified(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        if not self._should_index(event.src_path):
            return
        src = event.src_path
        log.info(f"Watcher — modified: {Path(src).name}")
        self._debounce(
            src,
            lambda: index_file(
                src, self.manifest, self.vector_store, self.chunker, self.embedder
            ),
        )

    def on_deleted(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        # A queued (re)index for this path is now moot — cancel it first.
        self._cancel_pending(event.src_path)
        if not self._should_track(event.src_path):
            return
        log.info(f"Watcher — deleted: {Path(event.src_path).name}")
        remove_file(event.src_path, self.manifest, self.vector_store)

    def on_moved(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        self._cancel_pending(event.src_path)
        log.info(
            f"Watcher — moved: {Path(event.src_path).name} "
            f"→ {Path(event.dest_path).name}"
        )
        # Remove old entry, index at new path. The two halves are filtered
        # independently: a file can move out of an excluded dir into a watched
        # one (nothing to remove, but index the destination) or vice versa.
        if self._should_track(event.src_path):
            remove_file(event.src_path, self.manifest, self.vector_store)
        if self._should_index(event.dest_path):
            dest = event.dest_path
            self._debounce(
                dest,
                lambda: index_file(
                    dest, self.manifest, self.vector_store, self.chunker, self.embedder
                ),
            )


# ── Watcher thread ─────────────────────────

def start_watcher(
    manifest: Manifest,
    vector_store: VectorStore,
    chunker: Chunker,
    embedder: Embedder,
    stopped: Event | None = None,
) -> BaseObserver:
    """
    Start the watchdog observer in a background thread.

    Watches all directories listed in config.yaml watch.directories.
    Setting `stopped` drops changes that are still waiting to be indexed.
    Returns the Observer so main.py can stop it on shutdown.

    Usage:
        observer = start_watcher(manifest, vector_store, chunker, embedder)
        # ... app runs ...
        observer.stop()
        observer.join()
    """
    cfg = _load_config()
    watch_dirs = _watch_dirs(cfg)
    debounce = cfg.get("watcher", {}).get("debounce_seconds", 2.0)
    exclude_globs, exclude_dir_names = get_exclusions(cfg)

    event_handler = MemexEventHandler(
        manifest=manifest,
        vector_store=vector_store,
        chunker=chunker,
        embedder=embedder,
        debounce_seconds=debounce,
        exclude_globs=exclude_globs,
        exclude_dir_names=exclude_dir_names,
        stopped=stopped,
    )

    observer = Observer()
    for directory in watch_dirs:
        dir_path = Path(directory)
        if dir_path.exists():
            observer.schedule(event_handler, str(dir_path), recursive=True)
            log.info(f"Watching: {dir_path}")
        else:
            log.warning(f"Watch directory not found — skipping: {dir_path}")

    observer.start()
    log.info("Watchdog observer started")
    return observer