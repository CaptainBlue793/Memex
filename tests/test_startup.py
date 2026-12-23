# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_startup.py
#  Which screen you land on when Memex opens, and
#  which models it has selected. Drives the real
#  ui/app.py; only the models, the vector store
#  and the indexer are replaced.
# ─────────────────────────────────────────

import os
import re
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from storage.manifest import Manifest
from utils.model_manager import EmbeddingManager, ModelInfo, OllamaManager
from utils.palette import streamlit_theme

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
    vector_store.current_dimension.return_value = 1024
    vector_store.embedder_changed.return_value = False
    state = MagicMock(ollama_running=True, installed=list(INSTALLED))

    st.cache_resource.clear()
    st.cache_data.clear()
    with (
        patch.dict(os.environ),
        patch("utils.logger.setup_logger"),
        patch("storage.manifest._default_db_path", lambda: db),
        patch("storage.vector_store.VectorStore", return_value=vector_store),
        patch("ingestion.embedder.Embedder",
              side_effect=lambda: MagicMock(embedding_dim=1024)),
        patch("agents.graph.MemexGraph") as graph,
        patch("ingestion.watcher.start_watcher") as start_watcher,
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
        state.graph, state.start_watcher = graph.return_value, start_watcher
        state.vector_store = vector_store
        yield state
    st.cache_resource.clear()
    st.cache_data.clear()


def _save_choice(llm="qwen3:14b", embed="BAAI/bge-m3"):
    os.environ["OLLAMA_MODEL"], os.environ["EMBED_MODEL"] = llm, embed


def _build_index(machine):
    manifest = Manifest(db_path=machine.db)
    manifest.init()
    # One searchable file, so the file-type filter has something to offer.
    manifest.upsert_file(str(Path(machine.db).parent / "note.md"), "h", 1, ".md", 1)
    manifest.complete_run(manifest.start_run(), 1, 1, 0, 0)


def _open() -> AppTest:
    app = AppTest.from_file(APP, default_timeout=60).run()
    assert not app.exception
    return app


def _on_setup(app) -> bool:
    return any("Welcome To Memex" in m.value for m in app.markdown)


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
    assert any("Ready To Index" in m.value for m in app.markdown)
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
    next(b for b in app.sidebar.button if "Change Models" in b.label).click().run()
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


@pytest.mark.parametrize("intent, names_model", [("files", False), ("content", True),
                                                  ("projects", False)])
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
    # A set: AppTest keeps the streamed drawing as well as the one that replaces
    # it, and the empty chat's tiles from before the question.
    assert {b.label for b in app.main.button if b not in _tiles(app)} == {r"trip\.pdf"}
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


def _tab(app, name):
    app.sidebar.radio(key="left_tab").set_value(name).run()
    assert not app.exception
    return app


# ── The left panel's tabs ───────────────────

def test_left_panel_opens_on_settings(chatting):
    app = _open()
    assert app.sidebar.radio(key="left_tab").value == "Settings"
    assert _button(app, "Re-index") and _button(app, "Change Models")
    assert app.sidebar.radio(key="appearance")


@pytest.mark.parametrize("tab", ["Chats", "Analytics", "Settings"])
def test_chat_stays_beside_every_tab(chatting, tab):
    app = _tab(_open(), tab)
    _ask(app, "one")
    assert _conversation(app) == ["one", "Answer to one"]
    assert app.sidebar.radio(key="left_tab").value == tab


def test_no_streamlit_warning_when_switching_tabs(chatting, monkeypatch):
    """Streamlit warns once per process about a keyed widget with a default; reset that."""
    from streamlit.elements.lib import policies
    monkeypatch.setattr(policies, "_shown_default_value_warning", False)
    app = _tab(_open(), "Chats")
    assert not app.warning


def test_analytics_fits_the_left_panel(chatting):
    app = _tab(_open(), "Analytics")
    assert any("Index Growth" in m.value for m in app.sidebar.markdown)
    assert not app.sidebar.columns                 # charts stack, none side by side
    assert not any('class="memex-title"' in m.value for m in app.sidebar.markdown)


def test_chats_tab_holds_the_chats_and_filters(chatting):
    app = _tab(_open(), "Chats")
    assert _button(app, "New Chat")
    app.sidebar.multiselect(key="filter_extensions")          # raises if missing
    assert not [b for b in app.sidebar.button if "Re-index" in b.label]


def test_filters_still_apply_when_their_tab_is_closed(chatting):
    app = _tab(_open(), "Chats")
    app.sidebar.multiselect(key="filter_extensions").set_value([".md"]).run()
    _tab(app, "Settings")
    _ask(app, "one")
    assert chatting.graph.stream.call_args.args[2].extensions == (".md",)
    assert any("Filtering · .md" in m.value for m in app.markdown)


# ── Title Case ─────────────────────────────

_TITLE_HTML = re.compile(
    r'class="memex-(?:section|metric-label|tagline|empty-title|tile-kind|setup-title|step-title'
    r'|stat-label|page-section|chart-title|footnote)">([^<]+)<')


def _uncapitalised(labels):
    """The labels with a word that starts in lower case (file names and the like aside)."""
    return [t for t in labels if re.search(r"(?:^|[\s(])[a-z]", t)]


def _labels(app):
    """Every title and control label on screen; chats and starter questions are the user's words."""
    own_words = ("starter_", "chat_", "open_")
    widgets = [*app.button, *app.multiselect, *app.selectbox, *app.radio, *app.expander]
    return ([t for m in app.markdown for t in _TITLE_HTML.findall(m.value)]
            + [w.label for w in widgets
               if not (getattr(w, "key", None) or "").startswith(own_words)])


@pytest.mark.parametrize("tab", ["Chats", "Analytics", "Settings"])
def test_titles_and_labels_are_in_title_case(chatting, tab):
    labels = _labels(_tab(_open(), tab))
    assert len(labels) > 5
    assert not _uncapitalised(labels)


def test_setup_and_launch_screens_are_in_title_case(machine):
    setup = _labels(_open())
    assert "Welcome To Memex" in setup and "Language Model" in setup
    _save_choice()
    launch = _labels(_open())
    assert "Ready To Index" in launch
    assert not _uncapitalised(setup + launch)


# ── Starter tiles ──────────────────────────

def _tiles(app):
    return [b for b in app.button if (b.key or "").startswith("starter_")]


def test_empty_chat_offers_the_six_tiles(chatting):
    from ui.components import STARTER_QUESTIONS
    assert [b.label for b in _tiles(_open())] == [q for _, q in STARTER_QUESTIONS]


def test_a_tile_asks_its_question(chatting):
    app = _open()
    app.button(key="starter_0").click().run()
    assert _conversation(app) == ["How many projects do I have?",
                                  "Answer to How many projects do I have?"]


def test_tiles_leave_once_the_chat_starts(chatting):
    app = _open()
    _ask(app, "one")
    # AppTest keeps the drawing from before the answer's rerun; the browser
    # clears it. A plain run shows what's left on screen.
    assert not _tiles(app.run())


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
    app = _tab(_open(), "Chats")
    _ask(app, "one")
    _button(app, "New Chat").click().run()
    assert _conversation(app) == []
    _ask(app, "two")
    assert chatting.graph.stream.call_args.args[1] == []      # no history carried over
    _button(app, "one").click().run()
    assert _conversation(app) == ["one", "Answer to one"]


def test_older_chats_stay_reachable(chatting):
    app = _tab(_open(), "Chats")
    for n in range(8):
        _ask(app, f"question {n}")
        _button(app, "New Chat").click().run()
    _button(app, "question 0").click().run()
    assert _conversation(app) == ["question 0", "Answer to question 0"]


def test_delete_needs_confirming_and_is_permanent(chatting):
    app = _tab(_open(), "Chats")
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


# ── Indexing in the background ─────────────

@pytest.fixture
def slow_index(chatting):
    """Indexing that reports 40 of 100 files, then waits for `release()`."""
    gate = threading.Event()

    def _run(*args, on_progress, **kwargs):
        on_progress(40, 100)
        gate.wait(20)

    chatting.run_index.side_effect = _run
    chatting.release = gate.set
    yield chatting
    gate.set()


def _wait_for(condition):
    deadline = time.time() + 20
    while not condition():
        assert time.time() < deadline, "timed out"
        time.sleep(0.02)


def _sidebar_text(app) -> str:
    return " ".join(m.value for m in app.sidebar.markdown)


def _banner(app) -> bool:
    return any("still reading your files" in i.value for i in app.info)


def test_can_chat_while_files_are_being_read(slow_index):
    app = _open()
    _ask(app, "one")
    assert _conversation(app) == ["one", "Answer to one"]
    assert "40 of 100" in _sidebar_text(app)
    slow_index.release()


def test_incomplete_index_is_pointed_out_only_the_first_time(slow_index):
    app = _open()                       # finished before: this is only a catch-up
    assert not _banner(app)
    with Manifest(db_path=slow_index.db)._conn() as conn:
        conn.execute("UPDATE index_runs SET status = 'interrupted'")
    assert _banner(app.run())
    slow_index.release()


def test_reindex_button_runs_in_the_background(chatting):
    app = _open()
    _wait_for(lambda: chatting.run_index.call_count == 1)
    _wait_for(lambda: not _button(app.run(), "Re-index").disabled)
    _button(app, "Re-index").click().run()
    assert not app.exception
    _wait_for(lambda: chatting.run_index.call_count == 2)
    assert chatting.run_index.call_args.kwargs["force"] is True


def test_reindex_is_not_offered_while_running(slow_index):
    app = _open()
    assert _button(app, "Re-index").disabled
    slow_index.release()


def test_index_progress_is_watched_from_every_tab(slow_index):
    """Its fragment is what reruns the page when reading ends, clearing the banner."""
    app = _open()
    with patch.object(st, "experimental_fragment", wraps=st.experimental_fragment) as fragment:
        _tab(app, "Chats")
    assert any(c.kwargs.get("run_every") for c in fragment.call_args_list)
    slow_index.release()


def test_second_tab_does_not_index_again(chatting):
    _open()
    _open()
    time.sleep(0.2)
    chatting.run_index.assert_called_once()


def test_changing_the_search_model_stops_the_old_indexing_first(chatting):
    """Two search models writing to one index would make it useless."""
    _open()
    _wait_for(lambda: chatting.run_index.call_count == 1)
    _save_choice(embed="all-mpnet-base-v2")
    _open()
    _wait_for(lambda: chatting.run_index.call_count == 2)
    old, new = [call.kwargs["stopped"] for call in chatting.start_watcher.call_args_list]
    assert old.is_set() and not new.is_set()


def test_same_size_but_different_search_model_reads_everything_again(chatting):
    """Two 1024-dim models still make incompatible vectors."""
    chatting.vector_store.embedder_changed.return_value = True
    _open()
    assert not Manifest(db_path=chatting.db).index_complete()
    chatting.vector_store.ensure_embedder.assert_called()


def test_emptied_vector_store_means_reading_everything_again(chatting):
    chatting.vector_store.current_dimension.return_value = None
    _open()
    assert not Manifest(db_path=chatting.db).index_complete()


# ── Light and dark ─────────────────────────

@pytest.fixture
def theme_home(chatting, tmp_path):
    """Save the appearance choice to a temporary .env, and restore Streamlit's theme after."""
    os.environ["MEMEX_HOME"] = str(tmp_path / "home")      # patch.dict in `machine` restores it
    os.environ["MEMEX_THEME"] = "system"
    saved = {k: st._config.get_option(f"theme.{k}") for k in streamlit_theme("light")}
    yield tmp_path / "home"
    for k, v in saved.items():
        st._config.set_option(f"theme.{k}", v)


def test_appearance_switch_starts_on_the_saved_choice(theme_home):
    os.environ["MEMEX_THEME"] = "light"
    app = _open()
    assert app.sidebar.radio(key="appearance").value == "Light"


def test_appearance_switch_saves_and_applies_the_choice(theme_home):
    app = _open()
    app.sidebar.radio(key="appearance").set_value("Dark").run()
    assert not app.exception
    assert "MEMEX_THEME=dark" in (theme_home / ".env").read_text(encoding="utf-8")
    assert st._config.get_option("theme.base") == "dark"
    assert st._config.get_option("theme.backgroundColor") == streamlit_theme("dark")["backgroundColor"]


def test_launch_passes_theme_flags():
    import main
    with patch.object(main.subprocess, "Popen") as popen, \
            patch.object(main, "resolved_mode", return_value="dark"):
        main.launch_streamlit()
    cmd = popen.call_args.args[0]
    at = cmd.index("--theme.base")
    assert cmd[at:at + 2] == ["--theme.base", "dark"]
    assert "--theme.backgroundColor" in cmd


def test_appearance_switch_keeps_the_other_sidebar_choices(theme_home):
    app = _tab(_open(), "Chats")
    app.sidebar.multiselect(key="filter_extensions").set_value([".md"]).run()
    _tab(app, "Settings")
    app.sidebar.radio(key="appearance").set_value("Dark").run()
    assert not app.exception
    assert app.sidebar.radio(key="left_tab").value == "Settings"
    assert app.session_state["filter_extensions"] == [".md"]


def test_appearance_switch_never_mixes_modes(theme_home):
    # Streamlit sends the theme before the switch's callback runs, so the run
    # the switch starts must still draw the CSS in the old mode; only the
    # rerun that follows is sent, and drawn, in the new one.
    import ui.styles
    os.environ["MEMEX_THEME"] = "light"
    from ui.theme import set_streamlit_theme
    set_streamlit_theme("light")
    drawn = []
    real = ui.styles.inject_css
    with patch("ui.styles.inject_css", side_effect=lambda mode: (drawn.append(mode), real(mode))):
        app = _open()
        app.sidebar.radio(key="appearance").set_value("Dark").run()
    assert not app.exception
    assert drawn == ["light", "light", "dark"]
