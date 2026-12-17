# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  storage/chat_store.py
#  Saves chats on this computer, so a refresh or restart doesn't lose them.
#
#  A separate file from manifest.db on purpose: the manifest can be deleted and
#  rebuilt from your files at any time, and chats can't.
# ─────────────────────────────────────────

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, fields
from datetime import datetime, timezone
from pathlib import Path

from agents.query_agent import RetrievedChunk
from agents.summarizer import SummarizerResponse
from utils.logger import get_logger

log = get_logger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS chats (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    title      TEXT NOT NULL            -- the first question
);
-- One question and its answer.
CREATE TABLE IF NOT EXISTS turns (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id    INTEGER NOT NULL REFERENCES chats (id) ON DELETE CASCADE,
    question   TEXT NOT NULL,
    answer     TEXT NOT NULL,           -- the SummarizerResponse, as JSON
    asked_at   TEXT NOT NULL            -- ISO-8601 UTC timestamp
);
CREATE INDEX IF NOT EXISTS idx_turns_chat_id ON turns (chat_id);
"""

_CHUNK_FIELDS = {field.name for field in fields(RetrievedChunk)}


@dataclass(frozen=True)
class Chat:
    id: int
    title: str


def _to_json(response: SummarizerResponse) -> str:
    data = {**vars(response), "chunks": [asdict(chunk) for chunk in response.chunks]}
    # `default` is for re-ranker scores, which are numpy floats.
    return json.dumps(data, ensure_ascii=False, default=float)


def _from_json(text: str) -> SummarizerResponse:
    data = json.loads(text)
    data["chunks"] = [
        # Skip fields a different version of Memex may have saved.
        RetrievedChunk(**{k: v for k, v in chunk.items() if k in _CHUNK_FIELDS})
        for chunk in data["chunks"]
    ]
    return SummarizerResponse(**data)


class ChatStore:
    """
    Saved chats, newest first.

    Usage:
        store = ChatStore("data/chats.db")
        chat_id = store.add_turn(None, "what is Raft?", response)   # new chat
        store.add_turn(chat_id, "and Paxos?", response)
        messages = store.load(chat_id)
    """

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON;")
        # Overwrite deleted rows; by default their text stays in the file.
        conn.execute("PRAGMA secure_delete=ON;")
        try:
            with conn:              # commit, or roll back on an error
                yield conn
        finally:
            conn.close()

    def add_turn(self, chat_id: int | None, question: str, response: SummarizerResponse) -> int:
        """
        Save one question and its answer; returns the id of the chat it's in.
        Starts a new chat for None, or if the chat has been deleted since.
        """
        with self._conn() as conn:
            exists = conn.execute("SELECT 1 FROM chats WHERE id = ?", (chat_id,)).fetchone()
            if not exists:
                title = " ".join(question.split())
                chat_id = conn.execute(
                    "INSERT INTO chats (title) VALUES (?)", (title,)
                ).lastrowid
            conn.execute(
                "INSERT INTO turns (chat_id, question, answer, asked_at) VALUES (?, ?, ?, ?)",
                (chat_id, question, _to_json(response), datetime.now(timezone.utc).isoformat()),
            )
        assert chat_id is not None
        return chat_id

    def chats(self) -> list[Chat]:
        """Every saved chat, most recently used first."""
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT chats.id, chats.title
                FROM chats JOIN turns ON turns.chat_id = chats.id
                GROUP BY chats.id
                ORDER BY MAX(turns.id) DESC
                """
            ).fetchall()
        return [Chat(row["id"], row["title"]) for row in rows]

    def load(self, chat_id: int) -> list[dict]:
        """A chat's messages, oldest first, in the form the UI keeps them."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT question, answer FROM turns WHERE chat_id = ? ORDER BY id", (chat_id,)
            ).fetchall()
        messages: list[dict] = []
        for row in rows:
            messages.append({"role": "user", "content": row["question"]})
            messages.append({"role": "assistant", "response": _from_json(row["answer"])})
        return messages

    def delete(self, chat_id: int) -> None:
        """Permanently remove a chat."""
        with self._conn() as conn:
            conn.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
        log.info(f"Deleted chat {chat_id}")
