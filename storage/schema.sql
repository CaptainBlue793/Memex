-- ─────────────────────────────────────────
--  Memex — Personal AI Second Brain
--  storage/schema.sql
--  SQLite schema for the file manifest.
--  Run once on first startup via manifest.py
-- ─────────────────────────────────────────


-- Tracks every file that has been indexed by Memex.
-- One row per file. Updated whenever a file is re-indexed.

CREATE TABLE IF NOT EXISTS files (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    file_path       TEXT    NOT NULL UNIQUE,   -- absolute path on disk
    file_hash       TEXT    NOT NULL,           -- SHA-256 of file contents
    file_size_bytes INTEGER NOT NULL DEFAULT 0,
    extension       TEXT    NOT NULL,           -- e.g. '.pdf', '.md'
    chunk_count     INTEGER NOT NULL DEFAULT 0, -- how many chunks were produced
    indexed_at      TEXT    NOT NULL,           -- ISO-8601 UTC timestamp
    updated_at      TEXT    NOT NULL            -- last re-index timestamp
);


-- Index on file_path for fast lookup during change detection.
CREATE INDEX IF NOT EXISTS idx_files_path ON files (file_path);

-- Index on file_hash for fast duplicate detection.
CREATE INDEX IF NOT EXISTS idx_files_hash ON files (file_hash);


-- Stores per-chunk metadata.
-- Lets Memex display source snippets and file references in the UI.
CREATE TABLE IF NOT EXISTS chunks (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id         INTEGER NOT NULL REFERENCES files (id) ON DELETE CASCADE,
    chunk_index     INTEGER NOT NULL,           -- position of chunk within the file (0-based)
    chroma_id       TEXT    NOT NULL UNIQUE,    -- ID used in ChromaDB for this chunk
    char_count      INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT    NOT NULL
);


-- Index for fast lookup of all chunks belonging to a file.
CREATE INDEX IF NOT EXISTS idx_chunks_file_id ON chunks (file_id);

-- Index for fast lookup by ChromaDB ID (used during deletion/update).
CREATE INDEX IF NOT EXISTS idx_chunks_chroma_id ON chunks (chroma_id);


-- Full-text (keyword) index over chunk text — the BM25 half of hybrid retrieval.
-- Standalone FTS5 table keyed by chroma_id; kept in sync manually by manifest.py
-- (FTS5 virtual tables can't use foreign keys / cascades).
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    chroma_id UNINDEXED,
    text,
    tokenize = 'porter unicode61'
);


-- Tracks indexing run history.
-- Useful for the Streamlit status panel and debugging.
CREATE TABLE IF NOT EXISTS index_runs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at      TEXT    NOT NULL,
    completed_at    TEXT,                       -- NULL if still running or failed
    files_scanned   INTEGER NOT NULL DEFAULT 0,
    files_indexed   INTEGER NOT NULL DEFAULT 0,
    files_skipped   INTEGER NOT NULL DEFAULT 0,
    files_failed    INTEGER NOT NULL DEFAULT 0,
    trigger         TEXT    NOT NULL DEFAULT 'startup', -- startup | watcher | manual
    -- running | completed | failed | interrupted (carries on next run)
    -- | outdated (completed, but the vector store was emptied since)
    status          TEXT    NOT NULL DEFAULT 'running'
);


-- One row per question answered in the UI. Feeds the Analytics page.
-- Holds timings and scores only — never the question or answer text, so the
-- log reveals how Memex performs, not what the user asked it.
CREATE TABLE IF NOT EXISTS query_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    asked_at        TEXT    NOT NULL,           -- ISO-8601 UTC timestamp
    intent          TEXT    NOT NULL,           -- content | files | meta | chitchat | projects | recent
    latency_s       REAL    NOT NULL,           -- question → last token
    first_token_s   REAL,                       -- question → first token (NULL if nothing streamed)
    retrieval_s     REAL,                       -- retrieve + re-rank (NULL for meta/chitchat)
    chunks_used     INTEGER NOT NULL DEFAULT 0,
    top_score       REAL,                       -- best re-rank score, 0–1 (NULL if nothing retrieved)
    filtered        INTEGER NOT NULL DEFAULT 0, -- 1 if sidebar filters narrowed retrieval
    model           TEXT
);

CREATE INDEX IF NOT EXISTS idx_query_log_asked_at ON query_log (asked_at);