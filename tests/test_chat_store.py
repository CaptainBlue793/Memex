# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_chat_store.py
#  Chats saved on disk: what comes back, and what is gone after a delete.
# ─────────────────────────────────────────

import numpy as np
import pytest

from agents.query_agent import RetrievedChunk
from agents.summarizer import SummarizerResponse
from storage.chat_store import ChatStore


@pytest.fixture
def path(tmp_path):
    return tmp_path / "chats.db"


@pytest.fixture
def store(path):
    return ChatStore(path)


def _answer(text="An answer", **kwargs) -> SummarizerResponse:
    return SummarizerResponse(text=text, sources=[], **kwargs)


def test_an_answer_comes_back_complete(store, path):
    chunk = RetrievedChunk(
        id="c1", text="passage — ünïcode", file_path="/d/a.md", file_name="a.md",
        extension=".md", chunk_index=2, char_count=7, distance=0.25,
        rerank_score=np.float32(0.5),       # what the re-ranker really returns
    )
    saved = SummarizerResponse(
        text="See [1]", sources=["a.md"], chunks=[chunk], latency_s=4.2, model="qwen3:14b",
    )
    chat_id = store.add_turn(None, "what is a?", saved)

    # A new store: nothing may depend on the one that did the saving.
    question, answer = ChatStore(path).load(chat_id)
    assert question == {"role": "user", "content": "what is a?"}
    assert answer["role"] == "assistant"
    assert vars(answer["response"]) == vars(saved)


def test_found_files_come_back(store):
    chat_id = store.add_turn(None, "where is a?", _answer(files=["/d/a.md"]))
    assert store.load(chat_id)[1]["response"].files == ["/d/a.md"]


def test_turns_stay_in_order_and_in_their_own_chat(store):
    first = store.add_turn(None, "one", _answer())
    second = store.add_turn(None, "other", _answer())
    assert store.add_turn(first, "two", _answer()) == first
    assert [m["content"] for m in store.load(first) if m["role"] == "user"] == ["one", "two"]
    assert [m["content"] for m in store.load(second) if m["role"] == "user"] == ["other"]


def test_listed_by_last_use_and_named_after_the_first_question(store):
    first = store.add_turn(None, "first\n  question", _answer())
    second = store.add_turn(None, "second", _answer())
    store.add_turn(first, "a later question", _answer())
    assert [(c.id, c.title) for c in store.chats()] == [
        (first, "first question"), (second, "second"),
    ]


def test_nothing_saved_yet(store):
    assert store.chats() == []


def test_delete_removes_only_that_chat(store):
    gone = store.add_turn(None, "one", _answer())
    kept = store.add_turn(None, "two", _answer())
    store.delete(gone)
    assert [c.id for c in store.chats()] == [kept]
    assert store.load(gone) == []
    assert len(store.load(kept)) == 2


def test_deleted_text_does_not_stay_in_the_file(store, path):
    chat_id = store.add_turn(None, "my-private-question", _answer("my-private-answer"))
    assert b"my-private-answer" in path.read_bytes()
    store.delete(chat_id)
    for file in path.parent.iterdir():
        assert b"my-private" not in file.read_bytes()


def test_a_chat_deleted_elsewhere_continues_as_a_new_one(store):
    """Deleted in another tab while this one still had it open."""
    chat_id = store.add_turn(None, "one", _answer())
    store.delete(chat_id)
    new_id = store.add_turn(chat_id, "two", _answer())
    assert [c.title for c in store.chats()] == ["two"]
    assert len(store.load(new_id)) == 2
