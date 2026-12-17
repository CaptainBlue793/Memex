# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_startup.py
#  Which screen you land on when Memex opens, and
#  which models it has selected. Drives the real
#  ui/app.py; only the models, the vector store
#  and the indexer are replaced.
# ─────────────────────────────────────────

import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from storage.manifest import Manifest
from utils.model_manager import EmbeddingManager, ModelInfo, OllamaManager

APP = str(Path(__file__).resolve().parents[1] / "ui" / "app.py")

# Ollama lists the most recently changed model first, not the one in use.
INSTALLED = ["gemma4:26b", "qwen3:14b", "phi4:14b"]


@pytest.fixture
def machine(tmp_path):
    """A computer with Ollama running, no saved choice and no index yet."""
    db = tmp_path / "manifest.db"
    vector_store = MagicMock()
    vector_store.count.return_value = 0
    vector_store.ensure_dimension.return_value = False
    state = MagicMock(ollama_running=True, installed=list(INSTALLED))

    st.cache_resource.clear()
    st.cache_data.clear()
    with (
        patch.dict(os.environ),
        patch("utils.logger.setup_logger"),
        patch("storage.manifest._default_db_path", lambda: db),
        patch("storage.vector_store.VectorStore", return_value=vector_store),
        patch("ingestion.embedder.Embedder"),
        patch("agents.graph.MemexGraph") as graph,
        patch("ingestion.watcher.start_watcher"),
        patch("ingestion.watcher.run_full_index") as run_index,
        patch("ui.model_setup.save_model_config") as save,
        patch.object(OllamaManager, "is_ollama_running", lambda self: state.ollama_running),
        patch.object(OllamaManager, "list_installed_models",
                     lambda self: [ModelInfo(n, "9 GB", "") for n in state.installed]),
        patch.object(EmbeddingManager, "is_model_downloaded", lambda self, name: True),
    ):
        os.environ.pop("OLLAMA_MODEL", None)
        os.environ.pop("EMBED_MODEL", None)
        state.db, state.run_index, state.save = db, run_index, save
        state.graph = graph.return_value
        yield state
    st.cache_resource.clear()
    st.cache_data.clear()


def _save_choice(llm="qwen3:14b", embed="BAAI/bge-m3"):
    os.environ["OLLAMA_MODEL"], os.environ["EMBED_MODEL"] = llm, embed


def _build_index(machine):
    manifest = Manifest(db_path=machine.db)
    manifest.init()
    manifest.complete_run(manifest.start_run(), 1, 1, 0, 0)


def _open() -> AppTest:
    app = AppTest.from_file(APP, default_timeout=60).run()
    assert not app.exception
    return app


def _on_setup(app) -> bool:
    return any("Welcome to Memex" in m.value for m in app.markdown)


def _picked(app, key) -> str:
    return app.selectbox(key=key).value[1]


def test_returning_user_goes_straight_to_chat(machine):
    _save_choice()
    _build_index(machine)
    app = _open()
    assert not _on_setup(app)
    assert len(app.chat_input) == 1
    machine.run_index.assert_called_once()


def test_first_index_still_waits_for_a_click(machine):
    """Reading the whole home folder is a big step; never start it unasked."""
    _save_choice()
    app = _open()
    assert not _on_setup(app)
    assert any("Ready to index" in m.value for m in app.markdown)
    machine.run_index.assert_not_called()


def test_first_visit_shows_setup_with_the_configured_model_picked(machine):
    app = _open()
    assert _on_setup(app)
    assert _picked(app, "llm_select") == "qwen3:14b"
    assert _picked(app, "embed_select") == "BAAI/bge-m3"


def test_setup_is_shown_when_ollama_is_not_running(machine):
    _save_choice()
    _build_index(machine)
    machine.ollama_running = False
    app = _open()
    assert _on_setup(app)
    assert "Ollama is not running" in app.error[0].value


def test_setup_offers_the_saved_model_when_it_was_uninstalled(machine):
    _save_choice(llm="my-model:7b")
    _build_index(machine)
    app = _open()
    assert _on_setup(app)
    assert _picked(app, "llm_select") == "my-model:7b"
    assert app.button(key="btn_llm_install")


def test_change_models_starts_from_the_models_in_use(machine):
    """Landing on another search model here would wipe the index on launch."""
    _save_choice(llm="phi4:14b", embed="all-mpnet-base-v2")
    _build_index(machine)
    app = _open()
    next(b for b in app.sidebar.button if "Change models" in b.label).click().run()
    assert not app.exception
    assert _on_setup(app)
    assert _picked(app, "llm_select") == "phi4:14b"
    assert _picked(app, "embed_select") == "all-mpnet-base-v2"


def test_picking_another_model_is_kept_and_saved(machine):
    app = _open()
    for name in ("gemma4:26b", "phi4:14b"):     # changing your mind works too
        picker = app.selectbox(key="llm_select")
        label = next(o for o in picker.options if name in o)
        picker.set_value((label, name)).run()
        assert _on_setup(app)
        assert _picked(app, "llm_select") == name
    next(b for b in app.button if "Launch Index" in b.label).click().run()
    assert not app.exception
    machine.save.assert_called_once_with("phi4:14b", "BAAI/bge-m3")
    assert len(app.chat_input) == 1


@pytest.mark.parametrize("intent, names_model", [("files", False), ("content", True)])
def test_answer_shows_its_files_and_credits_the_model_only_if_used(machine, intent, names_model):
    _save_choice()
    _build_index(machine)
    machine.graph.stream.side_effect = lambda *a: iter(["An answer"])
    machine.graph.last_files = ["/docs/trip.pdf"]
    machine.graph.last_sources, machine.graph.last_chunks = ["trip.pdf"], []
    machine.graph.last_intent, machine.graph.last_retrieval_s = intent, None
    app = _open()
    app.chat_input[0].set_value("where is my trip file?").run()
    assert not app.exception
    # A set: AppTest keeps the streamed drawing as well as the one that replaces it.
    assert {b.label for b in app.main.button} == {r"trip\.pdf"}
    footer = next(m.value for m in app.markdown if "memex-answer-meta" in m.value and "<div" in m.value)
    assert ("qwen3:14b" in footer) is names_model


# ── Saved chats ────────────────────────────

@pytest.fixture
def chatting(machine):
    """A returning user whose questions all get an answer."""
    _save_choice()
    _build_index(machine)
    machine.graph.stream.side_effect = lambda query, *a: iter([f"Answer to {query}"])
    machine.graph.last_files = machine.graph.last_sources = machine.graph.last_chunks = []
    machine.graph.last_intent, machine.graph.last_retrieval_s = "content", None
    return machine


def _ask(app, question):
    app.chat_input[0].set_value(question).run()
    assert not app.exception


def _conversation(app) -> list[str]:
    return [m["content"] if m["role"] == "user" else m["response"].text
            for m in app.session_state["messages"]]


def _button(app, text):
    return next(b for b in app.sidebar.button if text in b.label)


def test_chat_survives_a_refresh(chatting):
    app = _open()
    _ask(app, "one")
    _ask(app, "two")
    refreshed = _open()
    assert _conversation(refreshed) == ["one", "Answer to one", "two", "Answer to two"]
    # And it carries on as the same chat, with its history.
    _ask(refreshed, "three")
    assert chatting.graph.stream.call_args.args[1][0]["content"] == "one"
    assert len(_conversation(_open())) == 6


def test_new_chat_keeps_the_old_one_in_the_list(chatting):
    app = _open()
    _ask(app, "one")
    _button(app, "New chat").click().run()
    assert _conversation(app) == []
    _ask(app, "two")
    assert chatting.graph.stream.call_args.args[1] == []      # no history carried over
    _button(app, "one").click().run()
    assert _conversation(app) == ["one", "Answer to one"]


def test_older_chats_stay_reachable(chatting):
    app = _open()
    for n in range(8):
        _ask(app, f"question {n}")
        _button(app, "New chat").click().run()
    _button(app, "question 0").click().run()
    assert _conversation(app) == ["question 0", "Answer to question 0"]


def test_delete_needs_confirming_and_is_permanent(chatting):
    app = _open()
    _ask(app, "one")
    app.sidebar.button(key="confirm_delete_chat").click().run()
    assert not app.exception
    assert _conversation(app) == []
    assert _conversation(_open()) == []


def test_answer_is_still_shown_when_it_cannot_be_saved(chatting):
    with patch("storage.chat_store.ChatStore.add_turn", side_effect=OSError("disk full")):
        app = _open()
        _ask(app, "one")
        assert _conversation(app) == ["one", "Answer to one"]
        assert "saved" in app.warning[0].value
    _ask(app, "two")
    assert not app.warning
