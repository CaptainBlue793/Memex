# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  storage/manifest.py
# Database controller
#  SQLite manifest — tracks indexed files, chunks, and indexing run history.

# The Manifest class is the only thing in the codebase that interacts with the manifest.db SQLite database. Nobody else should read/write the manifest.db file directly. This centralises all DB logic and ensures we can easily switch to a different storage backend in the future if needed.

# You do not write SQL queries outside of this file. All interactions with the manifest.db database must go through the Manifest class methods. This includes both reading and writing data.

# ─────────────────────────────────────────

import re
import sqlite3
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path, PurePath
from typing import Generator

from utils.paths import data_path

import yaml

from utils.logger import get_logger

log = get_logger(__name__)


def _to_fts_query(query: str) -> str:
    """
    Turn a natural-language query into a safe FTS5 MATCH expression.

    Each word becomes a quoted term OR-ed together, so we match chunks
    containing ANY query term (recall-oriented) and never hit an FTS5 syntax
    error from stray punctuation. Returns "" if there are no usable terms.
    """
    terms = re.findall(r"\w+", query.lower())
    return " OR ".join(f'"{t}"' for t in terms)


def _load_config() -> dict:
    config_path = Path(__file__).resolve().parents[1] / "config.yaml"
    if config_path.exists():
        with open(config_path) as f:
            data=yaml.safe_load(f)
            
        if data is not None:
            storage_config = data.get("storage", {})
            return storage_config
        
    return {}


def _default_db_path() -> Path:
    cfg = _load_config()
    return data_path(cfg.get("manifest_db", "data/manifest.db"))


def _schema_path() -> Path:
    return Path(__file__).parent / "schema.sql"


class Manifest:
    """
    SQLite-backed manifest of all files indexed by Memex.

    Usage:
        manifest = Manifest()
        manifest.init()  # creates tables if they don't exist

        manifest.upsert_file(
            file_path="/home/user/notes.md",
            file_hash="abc123...",
            file_size_bytes=2048,
            extension=".md",
            chunk_count=4,
        )

        if manifest.has_changed("/home/user/notes.md", "newHash"):
            print("File changed — re-index needed")
    """

    def __init__(self, db_path: str | Path | None = None):
        self.db_path = Path(db_path) if db_path else _default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        log.info(f"Manifest DB: {self.db_path}")

    # ── Context manager ────────────────────

    @contextmanager
    def _conn(self) -> Generator[sqlite3.Connection, None, None]:
        """Yield a SQLite connection with row_factory and WAL mode enabled."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")   # safe concurrent reads
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ── Initialisation ─────────────────────

    def init(self) -> None:
        """Create all tables from schema.sql if they don't already exist."""
        schema = _schema_path().read_text(encoding="utf-8")
        with self._conn() as conn:
            conn.executescript(schema)
        log.info("Manifest schema initialised")

    # ── File operations ────────────────────

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def upsert_file(
        self,
        file_path: str | Path,
        file_hash: str,
        file_size_bytes: int,
        extension: str,
        chunk_count: int,
    ) -> int:
        """
        Insert or update a file record. Returns the file's row id.

        If the file already exists (same path), its hash, size, chunk_count,
        and updated_at are refreshed.
        """
        now = self._now()
        file_path_str = str(file_path)

        with self._conn() as conn:
            # Use RETURNING to get the row id. cursor.lastrowid is NOT reliable
            # here: on the ON CONFLICT DO UPDATE path (i.e. re-indexing an existing
            # file) SQLite leaves last_insert_rowid() untouched, so on a fresh
            # connection lastrowid comes back as 0 — which would then be written
            # as a bogus file_id into the chunks table (FK violation) and silently
            # break every re-index. RETURNING gives the real id for both the
            # INSERT and the UPDATE branch.
            row = conn.execute(
                """
                INSERT INTO files
                    (file_path, file_hash, file_size_bytes, extension,
                     chunk_count, indexed_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(file_path) DO UPDATE SET
                    file_hash       = excluded.file_hash,
                    file_size_bytes = excluded.file_size_bytes,
                    chunk_count     = excluded.chunk_count,
                    updated_at      = excluded.updated_at
                RETURNING id
                """,
                (
                    file_path_str,
                    file_hash,
                    file_size_bytes,
                    extension,
                    chunk_count,
                    now,
                    now
                ),
            ).fetchone()
            file_id = row["id"] if row is not None else None

        log.debug(f"Upserted file record: {Path(file_path_str).name} (id={file_id})")

        assert file_id is not None, "upsert_file: Failed to return row id"
        return file_id

    def get_file(self, file_path: str | Path) -> sqlite3.Row | None:
        """Return the manifest row for a file path, or None if not indexed."""
        with self._conn() as conn:
            return conn.execute(
                "SELECT * FROM files WHERE file_path = ?", (str(file_path),)
            ).fetchone()

    def has_changed(self, file_path: str | Path, current_hash: str) -> bool:
        """
        Return True if the file is new or its hash differs from the manifest.
        Used by the watcher to decide whether re-indexing is needed.
        """
        row = self.get_file(file_path)
        if row is None:
            return True  # new file — never indexed
        
        stored_hash = row["file_hash"]
        if stored_hash != current_hash:
            return True  # file changed since last index
        else:
            return False  # file unchanged

    def delete_file(self, file_path: str | Path) -> None:
        """
        Remove a file and all its chunks from the manifest.

        The chunks table cascades via ON DELETE CASCADE; the FTS index has no
        foreign keys, so we clear its rows explicitly (before the cascade drops
        the chunk rows we join against).
        """
        with self._conn() as conn:
            conn.execute(
                """
                DELETE FROM chunks_fts WHERE chroma_id IN (
                    SELECT c.chroma_id FROM chunks c
                    JOIN files f ON c.file_id = f.id
                    WHERE f.file_path = ?
                )
                """,
                (str(file_path),),
            )
            conn.execute("DELETE FROM files WHERE file_path = ?", (str(file_path),))
        log.info(f"Deleted manifest entry: {Path(str(file_path)).name}")

    def all_indexed_paths(self) -> list[str]:
        """Return all file paths currently in the manifest."""
        with self._conn() as conn:
            rows = conn.execute("SELECT file_path FROM files").fetchall()
        return [row["file_path"] for row in rows]

    # ── Chunk operations ───────────────────

    def upsert_chunks(
        self,
        file_id: int,
        chroma_ids: list[str],
        char_counts: list[int],
        texts: list[str] | None = None,
        file_hash: str | None = None,
    ) -> None:
        """
        Record chunk metadata for a file after embedding, and (if `texts` is
        given) index the chunk text for keyword/BM25 search.

        Clears the file's existing chunks + FTS rows first (handles re-indexing).

        `file_hash`, if given, marks the file as done in the same transaction, so
        a file can't end up marked as done without its chunks.
        """
        now = self._now()
        records = [
            (file_id, index, chroma_id, char_count, now)
            for index, (chroma_id, char_count) in enumerate(zip(chroma_ids, char_counts))
        ]
        with self._conn() as conn:
            # Drop old FTS rows (keyed by chroma_id) before the chunk rows go.
            conn.execute(
                "DELETE FROM chunks_fts WHERE chroma_id IN "
                "(SELECT chroma_id FROM chunks WHERE file_id = ?)",
                (file_id,),
            )
            conn.execute("DELETE FROM chunks WHERE file_id = ?", (file_id,))
            conn.executemany(
                """
                INSERT INTO chunks
                    (file_id, chunk_index, chroma_id, char_count, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                records,
            )
            if texts is not None:
                conn.executemany(
                    "INSERT INTO chunks_fts (chroma_id, text) VALUES (?, ?)",
                    list(zip(chroma_ids, texts)),
                )
            if file_hash is not None:
                conn.execute("UPDATE files SET file_hash = ? WHERE id = ?", (file_hash, file_id))
        log.debug(f"Saved {len(chroma_ids)} chunk records for file_id={file_id}")

    def keyword_search(self, query: str, top_k: int) -> list[tuple[str, float]]:
        """
        BM25 keyword search over chunk text. Returns (chroma_id, score) pairs,
        best match first. SQLite's bm25() returns lower (more negative) for a
        better match, so ordering ascending puts the best results first.
        """
        fts_query = _to_fts_query(query)
        if not fts_query:
            return []
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT chroma_id, bm25(chunks_fts) AS score
                FROM chunks_fts
                WHERE chunks_fts MATCH ?
                ORDER BY score
                LIMIT ?
                """,
                (fts_query, top_k),
            ).fetchall()
        return [(row["chroma_id"], row["score"]) for row in rows]

    def get_chroma_ids(self, file_path: str | Path) -> list[str]:
        """Return all ChromaDB chunk IDs for a given file (used for deletion)."""
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT c.chroma_id FROM chunks c
                JOIN files f ON c.file_id = f.id
                WHERE f.file_path = ?
                ORDER BY c.chunk_index
                """,
                (str(file_path),),
            ).fetchall()
        return [row["chroma_id"] for row in rows]

    def all_chroma_ids(self) -> set[str]:
        """The ChromaDB ids of every recorded chunk."""
        with self._conn() as conn:
            rows = conn.execute("SELECT chroma_id FROM chunks").fetchall()
        return {row["chroma_id"] for row in rows}

    def redo_files_of(self, chroma_ids: list[str]) -> None:
        """Count the files these chunks belong to as changed, so they're indexed again."""
        with self._conn() as conn:
            conn.executemany(
                "UPDATE files SET file_hash = '' "
                "WHERE id = (SELECT file_id FROM chunks WHERE chroma_id = ?)",
                [(chroma_id,) for chroma_id in chroma_ids],
            )

    # ── Index run tracking ─────────────────

    def start_run(self, trigger: str = "startup") -> int:
        """Record the start of an indexing run. Returns the run id."""
        with self._conn() as conn:
            # Only one run goes at a time, so this one was cut off by closing Memex.
            conn.execute("UPDATE index_runs SET status = 'interrupted' WHERE status = 'running'")
            cursor = conn.execute(
                """
                INSERT INTO index_runs (started_at, trigger, status)
                VALUES (?, ?, 'running')
                """,
                (self._now(), trigger),
            )
            
            assert cursor.lastrowid is not None, "start_run: Failed to return run id"
            return cursor.lastrowid

    def complete_run(
        self,
        run_id: int,
        files_scanned: int,
        files_indexed: int,
        files_skipped: int,
        files_failed: int,
        status: str = "completed",
    ) -> None:
        """Update an indexing run record when it finishes."""
        with self._conn() as conn:
            conn.execute(
                """
                UPDATE index_runs SET
                    completed_at   = ?,
                    files_scanned  = ?,
                    files_indexed  = ?,
                    files_skipped  = ?,
                    files_failed   = ?,
                    status         = ?
                WHERE id = ?
                """,
                (
                    self._now(),
                    files_scanned,
                    files_indexed,
                    files_skipped,
                    files_failed,
                    status,
                    run_id,
                ),
            )
        log.info(
            f"Run {run_id} {status}: "
            f"scanned={files_scanned} indexed={files_indexed} "
            f"skipped={files_skipped} failed={files_failed}"
        )

    def index_complete(self) -> bool:
        """Whether every file has been read at least once since the index was last emptied."""
        with self._conn() as conn:
            row = conn.execute("SELECT 1 FROM index_runs WHERE status = 'completed'").fetchone()
        return row is not None

    def forget_vectors(self) -> None:
        """
        Note that the vector store has been emptied: every file with text counts as
        changed, so it's embedded again even if that takes several runs.
        """
        with self._conn() as conn:
            conn.execute("UPDATE files SET file_hash = '' WHERE chunk_count > 0")
            conn.execute("UPDATE index_runs SET status = 'outdated' WHERE status = 'completed'")

    # ── Stats ──────────────────────────────

    def stats(self) -> dict:
        """
        Return summary statistics for the Streamlit status panel.

        `total_files` counts searchable files only. Files that yielded no text
        (a photo with no words in it) are kept in the table so they aren't
        re-read every startup, but reporting them as "indexed" would overstate
        what can actually be asked about.
        """
        with self._conn() as conn:
            total_files = conn.execute(
                "SELECT COUNT(*) FROM files WHERE chunk_count > 0"
            ).fetchone()[0]
            total_chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            last_run = conn.execute(
                """
                SELECT started_at, status, files_indexed
                FROM index_runs
                ORDER BY id DESC LIMIT 1
                """
            ).fetchone()

        if last_run is not None:
            last_run = {
                "started_at": last_run["started_at"],
                "status": last_run["status"],
                "files_indexed": last_run["files_indexed"],
            }
        else:
            last_run = {"started_at": None, "status": None, "files_indexed": 0}

        return {
            "total_files": total_files,
            "total_chunks": total_chunks,
            "last_run_at": last_run["started_at"],
            "last_run_status": last_run["status"],
            "last_run_indexed": last_run["files_indexed"]
        }

    # ── Facets (populate the UI's retrieval filters) ───

    def distinct_extensions(self) -> list[tuple[str, int]]:
        """
        Every indexed file extension with its file count, most common first.

        Feeds the sidebar's "file type" filter, so the user only ever sees
        types that actually exist in their index.
        """
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT extension, COUNT(*) AS n
                FROM files
                WHERE extension <> '' AND chunk_count > 0
                GROUP BY extension
                ORDER BY n DESC, extension ASC
                """
            ).fetchall()
        return [(row["extension"], row["n"]) for row in rows]

    def distinct_folders(self, limit: int = 40) -> list[tuple[str, int]]:
        """
        The most file-dense parent directories, with their file counts.

        Feeds the sidebar's "folder" filter. SQLite has no path functions, so
        the parent is taken with pathlib in Python — the manifest holds one row
        per file (thousands, not millions), so pulling the paths back is cheap
        and far clearer than emulating a split in SQL.

        Returns at most `limit` folders, largest first.
        """
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT file_path FROM files WHERE chunk_count > 0"
            ).fetchall()
        counts = Counter(str(PurePath(row["file_path"]).parent) for row in rows)

        # Counter.most_common breaks ties by insertion order; sort explicitly so
        # equal-sized folders come back in a stable alphabetical order.
        ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        return ranked[:limit]

    # ── Analytics ──────────────────────────

    def log_query(
        self,
        intent: str,
        latency_s: float,
        first_token_s: float | None = None,
        retrieval_s: float | None = None,
        chunks_used: int = 0,
        top_score: float | None = None,
        filtered: bool = False,
        model: str | None = None,
    ) -> None:
        """Record the timings and scores of one answered question (never its text)."""
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO query_log
                    (asked_at, intent, latency_s, first_token_s, retrieval_s,
                     chunks_used, top_score, filtered, model)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    self._now(),
                    intent,
                    latency_s,
                    first_token_s,
                    retrieval_s,
                    chunks_used,
                    top_score,
                    int(filtered),
                    model,
                ),
            )

    def query_log(self, limit: int = 1000) -> list[dict]:
        """The most recent logged queries, oldest first (ready to plot)."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM query_log ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(row) for row in reversed(rows)]

    def index_growth(self) -> list[dict]:
        """
        Searchable files and chunks added per day, by when each file was FIRST
        indexed.

        A reconstruction from the files table rather than a stored history: a
        file deleted since has left no trace, and a re-indexed file contributes
        its current chunk count on its original day. Good for the shape of the
        curve; the headline totals come from stats().
        """
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT substr(indexed_at, 1, 10) AS day,
                       COUNT(*)                  AS files,
                       SUM(chunk_count)          AS chunks
                FROM files
                WHERE chunk_count > 0
                GROUP BY day
                ORDER BY day
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def index_composition(self) -> list[dict]:
        """Searchable files, chunks and bytes per extension, most chunks first."""
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT extension,
                       COUNT(*)             AS files,
                       SUM(chunk_count)     AS chunks,
                       SUM(file_size_bytes) AS bytes
                FROM files
                WHERE chunk_count > 0
                GROUP BY extension
                ORDER BY chunks DESC, extension ASC
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def index_runs(self, limit: int = 50) -> list[dict]:
        """The most recent indexing runs, oldest first."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM index_runs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(row) for row in reversed(rows)]