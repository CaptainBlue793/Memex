# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  agents/memory_updater.py
#  Triggered when files change on disk.
#  Re-indexes modified files and removes deleted files from the vector store.
# ─────────────────────────────────────────

from pathlib import Path

from ingestion.watcher import index_file, remove_file
from ingestion.chunker import Chunker
from ingestion.embedder import Embedder
from storage.manifest import Manifest
from storage.vector_store import VectorStore
from utils.file_types import is_supported
from utils.logger import get_logger

log = get_logger(__name__)


class MemoryUpdater:
    """
    Handles incremental updates to the Memex index when files change.

    This agent is called by the watchdog event handler (watcher.py)
    whenever a file is created, modified, moved, or deleted.

    It wraps the core index_file / remove_file functions from watcher.py
    and adds higher-level logic for bulk re-indexing and index health checks.

    Usage:
        updater = MemoryUpdater(manifest, vector_store, chunker, embedder)
        updater.on_file_changed("/home/user/notes.md")
        updater.on_file_deleted("/home/user/old_notes.md")
    """

    def __init__(
        self,
        manifest: Manifest,
        vector_store: VectorStore,
        chunker: Chunker,
        embedder: Embedder,
    ):
        self.manifest = manifest
        self.vector_store = vector_store
        self.chunker = chunker
        self.embedder = embedder
        log.debug("MemoryUpdater ready")

    # ---- File Change Handlers ----
    def on_file_changed(self, file_path: str | Path) -> str:
        """
        Re-index a file that was created or modified.

        Skips if the file hash hasn't changed (edit that didn't alter content).
        Returns the index status: 'indexed' | 'skipped' | 'failed' | 'unsupported'

        Args:
            file_path: Path to the changed file.
        """
        path = Path(file_path)

        if not is_supported(path):
            log.debug(f"MemoryUpdater — unsupported type, skipping: {path.name}")
            return "unsupported"

        log.info(f"MemoryUpdater — re-indexing: {path.name}")

        status = index_file(
            file_path=path,
            manifest=self.manifest,
            vector_store=self.vector_store,
            chunker=self.chunker,
            embedder=self.embedder,
        )

        log.info(f"MemoryUpdater — {path.name}: {status}")
        return status
    
    
    # ---- File Deletion and Movement Handlers ----
    def on_file_deleted(self, file_path: str | Path) -> None:
        """
        Remove a deleted file from the vector store and manifest.

        Args:
            file_path: Path to the file that was deleted.
        """
        path = Path(file_path)
        log.info(f"MemoryUpdater — removing deleted file: {path.name}")
        remove_file(
            file_path=path,
            manifest=self.manifest,
            vector_store=self.vector_store,
        )

    def on_file_moved(self, src_path: str | Path, dest_path: str | Path) -> None:
        """
        Handle a file rename or move.

        Removes the old entry and indexes the file at its new location.

        Args:
            src_path:  Original file path (now gone).
            dest_path: New file path.
        """
        log.info(
            f"MemoryUpdater — moved: {Path(src_path).name} "
            f"→ {Path(dest_path).name}"
        )
        
        remove_file(
            file_path=src_path,
            manifest=self.manifest,
            vector_store=self.vector_store,
        )
        
        if is_supported(dest_path):
            index_file(
                file_path=dest_path,
                manifest=self.manifest,
                vector_store=self.vector_store,
                chunker=self.chunker,
                embedder=self.embedder,
            )

    
    # ---- Re-indexing and Maintenance Utilities ----
    def reindex_all(self, force: bool = False) -> dict:
        """
        Re-index every file currently in the manifest.

        Useful as a manual 'rebuild index' action from the UI.
        If force=True, re-embeds even files whose hash hasn't changed.

        Args:
            force: If True, skip hash comparison and re-index everything.

        Returns:
            Dict with counts: indexed, empty, skipped, failed.
        """
        all_paths = self.manifest.all_indexed_paths()
        counters = {"indexed": 0, "empty": 0, "skipped": 0, "failed": 0}

        log.info(
            f"MemoryUpdater — full re-index of {len(all_paths)} files "
            f"(force={force})"
        )

        for file_path in all_paths:
            path = Path(file_path)
            if not path.exists():
                self.on_file_deleted(path)
                continue

            status = index_file(
                file_path=path,
                manifest=self.manifest,
                vector_store=self.vector_store,
                chunker=self.chunker,
                embedder=self.embedder,
                force=force,
            )

            if status in counters:
                counters[status] += 1

        log.info(
            f"MemoryUpdater — re-index complete: "
            f"indexed={counters['indexed']} "
            f"empty={counters['empty']} "
            f"skipped={counters['skipped']} "
            f"failed={counters['failed']}"
        )
        return counters

    # ---- Health Check and Diagnostics ----
    def health_check(self) -> dict:
        """
        Compare the manifest against ChromaDB to detect inconsistencies.

        Returns a report dict with:
            - manifest_files:   total files in manifest
            - vector_chunks:    total chunks in ChromaDB
            - orphaned_files:   files in manifest whose disk path is gone
            - status:           'healthy' | 'needs_cleanup'
        """
        indexed_paths = self.manifest.all_indexed_paths()
        manifest_files = len(indexed_paths)
        vector_chunks = self.vector_store.count()

        orphaned = [p for p in indexed_paths if not Path(p).exists()]
        status = "healthy" if not orphaned else "needs_cleanup"

        report = {
            "manifest_files": manifest_files,
            "vector_chunks": vector_chunks,
            "orphaned_files": len(orphaned),
            "orphaned_paths": orphaned,
            "status": status,
        }

        log.info(
            f"Health check — files={manifest_files} "
            f"chunks={vector_chunks} "
            f"orphaned={len(orphaned)} "
            f"status={status}"
        )
        return report