# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  ui/app.py
# ─────────────────────────────────────────

from pathlib import Path
import os
import sys
import threading
import time

# Add parent directory to path for imports when running directly
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st
import yaml

from ui.model_setup import (
    render_model_setup,
    get_selected_models,
    save_model_config,
    saved_models_ready,
)
from ui.styles import inject_css
from ui.theme import finish_theme, prepare_theme, render_appearance_switch
from ui.analytics import render_analytics
from ui.components import (
    BRAIN_IMG,
    chunk_relevance,
    render_sidebar_header,
    render_index_status,
    render_user_message,
    render_assistant_message,
    render_chat_list,
    render_filters,
    filters_from_state,
    render_filter_note,
    render_source_chips,
    render_source_chunks,
    render_empty_state,
    render_indexing_banner,
)
from agents.graph import MemexGraph
from agents.query_agent import RetrievalFilters
from agents.router import QueryIntent
from agents.summarizer import SummarizerResponse
from agents.memory_updater import MemoryUpdater
from ingestion.background import BackgroundIndexer
from ingestion.chunker import Chunker
from ingestion.embedder import Embedder
from storage.chat_store import ChatStore
from storage.manifest import Manifest
from storage.vector_store import VectorStore
from utils.logger import get_logger, setup_logger

setup_logger()
log = get_logger(__name__)


# ── Config ──────────────────────────────────────────────────────────

def _load_ui_config() -> dict:
    p = Path(__file__).resolve().parents[1] / "config.yaml"
    return yaml.safe_load(p.read_text()).get("ui", {}) if p.exists() else {}


ui_cfg = _load_ui_config()


def _page_icon() -> str:
    """
    Browser-tab icon: the brain PNG, resolved against the project root.

    config.yaml stores it as a relative path ("images/brain.png"), which
    Streamlit resolves against the CWD — so it only loaded when the app happened
    to be launched from the project root. Anchoring it to this file's parent
    makes it work from any working directory, and falls back to an emoji rather
    than letting a missing file break set_page_config.

    Note this is the *tab* icon only. In-page the brain is drawn from
    --brain-mask in styles.py: the PNG is full colour and can't take the accent.
    """
    icon = ui_cfg.get("page_icon", "🧠")
    if not icon or "/" not in icon and "\\" not in icon:
        return icon or "🧠"          # an emoji, not a path
    path = (Path(__file__).resolve().parents[1] / icon).resolve()
    return str(path) if path.is_file() else "🧠"


# ── Page config — must be first Streamlit call ───────────────────────
st.set_page_config(
    page_title = ui_cfg.get("page_title", "Memex"),
    page_icon  = _page_icon(),
    layout     = ui_cfg.get("layout",     "wide"),
    initial_sidebar_state = "expanded",
)
inject_css(prepare_theme())


# ── Resource initialisation ─────────────────────────────────────────

# One entry: keeping the previous models loaded too would fill the GPU, and the
# old vector store object stops working once another search model has emptied it.
@st.cache_resource(show_spinner="Loading Memex…", max_entries=1)
def init_resources(llm_model: str | None = None, embed_model: str | None = None):
    if llm_model:
        os.environ["OLLAMA_MODEL"] = llm_model
    if embed_model:
        os.environ["EMBED_MODEL"] = embed_model

    manifest     = Manifest()
    manifest.init()
    vector_store = VectorStore()
    chunker      = Chunker()
    embedder     = Embedder()
    graph        = MemexGraph(embedder, vector_store, manifest)
    chats        = ChatStore(manifest.db_path.with_name("chats.db"))

    log.info("Resources initialised")
    return dict(manifest=manifest, vector_store=vector_store,
                chunker=chunker, embedder=embedder, graph=graph, chats=chats)


@st.cache_resource(show_spinner=False)
def _index_slot() -> dict:
    """Holds the one BackgroundIndexer that all browser tabs share."""
    return {"lock": threading.Lock(), "indexer": None}


def start_indexing(
    manifest: Manifest, vector_store: VectorStore, chunker: Chunker, embedder: Embedder
) -> None:
    """Start catching up with the watched folders, unless that's already under way."""
    slot = _index_slot()
    with slot["lock"]:
        current = slot["indexer"]
        if current is not None:
            if current.embedder is embedder:
                return
            # The models were changed. Two search models must never write to the
            # same index, so the old one has to be done before the new one starts.
            with st.spinner("Finishing the current file…"):
                current.stop()

        # Empty after a reset or a deleted folder, or built by a model with
        # another vector size. Noted before the reset, so that being closed
        # in between costs time rather than leaving files unsearchable.
        # So does a different model that happens to make vectors of the same size.
        if (vector_store.current_dimension() != embedder.embedding_dim
                or vector_store.embedder_changed(embedder.model_name, embedder.embedding_dim)):
            manifest.forget_vectors()
        vector_store.ensure_embedder(embedder.model_name, embedder.embedding_dim)

        indexer = BackgroundIndexer(manifest, vector_store, chunker, embedder)
        indexer.watch()
        indexer.start()
        slot["indexer"] = indexer


# ── Session state ────────────────────────────────────────────────────

# The left half's tabs. Every new session opens on Settings.
LEFT_TABS = ("Chats", "Analytics", "Settings")
_FIRST_TAB = "Settings"

# Widget keys of the sidebar search filters.
_FILTER_KEYS = ("filter_extensions", "filter_folders", "filter_modified")

# Sidebar choices that must outlive a run which doesn't draw them: the filters
# (their tab may be closed) and the open tab (model setup draws no sidebar).
_KEPT_KEYS = (*_FILTER_KEYS, "left_tab")


def _index_started_before() -> bool:
    """
    Whether the user has launched the index before. The first launch reads every
    watched folder, so it always waits for a click; later ones only catch up.
    """
    manifest = Manifest()
    manifest.init()
    return manifest.stats()["last_run_at"] is not None


def _init_session():
    # The open tab starts in session state rather than as the radio's `index`:
    # a keyed widget with a non-first default whose value is also set through
    # session state (as _KEPT_KEYS does) makes Streamlit print a warning.
    defaults = dict(messages=[], indexing_done=False, setup_complete=False, launch_index_requested=False, show_model_setup=False,
                    left_tab=_FIRST_TAB)
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

    # A refresh or restart starts a new session, which would otherwise mean
    # repeating setup every time. Checked once per session, so that it can't
    # close the setup page while the user is choosing.
    if "resume_checked" not in st.session_state:
        st.session_state["resume_checked"] = True
        if saved_models_ready():
            st.session_state["setup_complete"] = True
            st.session_state["launch_index_requested"] = _index_started_before()

    # Streamlit discards a widget's state on any run where the widget isn't
    # drawn, so opening another tab (which hides the filters) would silently
    # reset them. Re-assigning each value detaches it from the widget and keeps
    # it across runs.
    for key in _KEPT_KEYS:
        if key in st.session_state:
            st.session_state[key] = st.session_state[key]


def _open_chat(chats: ChatStore, chat_id: int | None) -> None:
    """Show a saved chat, or an empty one for None."""
    st.session_state.chat_id = chat_id
    st.session_state.messages = chats.load(chat_id) if chat_id is not None else []
    st.session_state.chat_unsaved = False


def _delete_chat(chats: ChatStore, chat_id: int) -> None:
    chats.delete(chat_id)
    _open_chat(chats, None)


# ── Left half ────────────────────────────────────────────────────────
#
# The left half of the window is Streamlit's sidebar, widened to half the
# window by ui/styles.py. Three tabs pick what it shows; the chat in the right
# half stays put whichever is open.

def _render_index_panel(
    manifest: Manifest, vector_store: VectorStore, indexer: BackgroundIndexer, show: bool
) -> None:
    """
    Index stats that keep themselves up to date while files are being read.

    The fragment runs on every tab, drawn or not (`show`): it is what reruns the
    page once reading ends, which clears the chat's indexing banner.
    """
    was_running = indexer.progress.running

    # Streamlit holds these refreshes back while an answer is being written.
    @st.experimental_fragment(run_every=2.0 if was_running else None)
    def _panel():
        progress = indexer.progress
        if was_running and not progress.running:
            st.rerun()      # finished: redraw the page once and stop refreshing
        if show:
            stats = manifest.stats()
            stats["vector_chunks"] = vector_store.count()
            render_index_status(stats, progress)

    with st.sidebar:
        _panel()


def _render_chats_tab(manifest: Manifest, chats: ChatStore) -> None:
    """Saved chats, deleting the open one, and the search filters."""
    render_chat_list(chats.chats(), st.session_state.chat_id,
                     on_open=lambda chat_id: _open_chat(chats, chat_id))

    chat_id = st.session_state.chat_id
    if chat_id is not None:
        with st.sidebar.popover("✕  Delete this chat", use_container_width=True):
            st.markdown("This can't be undone.")
            st.button("Delete", key="confirm_delete_chat", type="primary",
                      on_click=_delete_chat, args=(chats, chat_id))

    # The file count doubles as the facet cache key.
    render_filters(manifest, manifest.stats().get("total_files", 0))


def _render_settings_tab(
    manifest: Manifest,
    vector_store: VectorStore,
    chunker: Chunker,
    embedder: Embedder,
) -> None:
    """Models, actions and appearance (the index panel is drawn by the caller)."""
    llm_model, embed_model = get_selected_models()
    st.sidebar.markdown(
        f"""
        <div class="memex-section">Models</div>
        <div class="memex-metric">
            <div class="memex-metric-label">LLM</div>
            <div class="memex-model-name">{llm_model}</div>
        </div>
        <div class="memex-metric">
            <div class="memex-metric-label">Embedding</div>
            <div class="memex-model-name">{embed_model}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if st.sidebar.button("⚙  Change models"):
        st.session_state["show_model_setup"] = True
        st.session_state["launch_index_requested"] = False
        st.session_state["llm_selected"] = False
        st.session_state["embedding_selected"] = False
        # Force re-indexing after a model switch — otherwise this session's
        # `indexing_done` flag stays True and start_indexing never runs with the
        # newly selected embedder.
        st.session_state["indexing_done"] = False
        st.rerun()


def _render_actions(
    manifest: Manifest,
    vector_store: VectorStore,
    chunker: Chunker,
    embedder: Embedder,
    indexer: BackgroundIndexer,
) -> None:
    """Re-index, health check and the appearance switch (Settings, under the index)."""
    st.sidebar.markdown(
        '<div class="memex-section">Actions</div>',
        unsafe_allow_html=True,
    )

    st.sidebar.button(
        "↺  Re-index files",
        disabled=indexer.progress.running,
        on_click=indexer.start,
        kwargs={"force": True, "trigger": "manual"},
    )

    if st.sidebar.button("◎  Health check"):
        updater = MemoryUpdater(
            manifest=manifest,
            vector_store=vector_store,
            chunker=chunker,
            embedder=embedder,
        )
        rpt = updater.health_check()
        if rpt["status"] == "healthy":
            st.sidebar.success(f"Healthy · {rpt['manifest_files']} files")
        else:
            st.sidebar.warning(f"{rpt['orphaned_files']} orphaned file(s)")

    render_appearance_switch()


def _render_left_half(
    manifest: Manifest,
    vector_store: VectorStore,
    chunker: Chunker,
    embedder: Embedder,
    chats: ChatStore,
    indexer: BackgroundIndexer,
) -> None:
    """Logo, the tab bar, the open tab's contents, and the footnote."""
    render_sidebar_header()

    # The marker lets ui/styles.py draw this radio as a tab bar.
    with st.sidebar.container():
        st.markdown('<span class="memex-tabs"></span>', unsafe_allow_html=True)
        tab = st.radio(
            "Left half", LEFT_TABS, horizontal=True,
            key="left_tab", label_visibility="collapsed",
        )

    if tab == "Chats":
        _render_chats_tab(manifest, chats)
    elif tab == "Settings":
        _render_settings_tab(manifest, vector_store, chunker, embedder)

    if ui_cfg.get("show_index_status", True):
        _render_index_panel(manifest, vector_store, indexer, show=tab == "Settings")

    if tab == "Settings":
        _render_actions(manifest, vector_store, chunker, embedder, indexer)
    elif tab == "Analytics":
        with st.sidebar:
            render_analytics(manifest, vector_store)

    # Footer reflects the active answer backend so the "local" claim stays honest.
    provider = os.getenv("LLM_PROVIDER", "ollama").lower()
    footer = (
        "Claude API · answers sent to cloud"
        if provider == "claude"
        else "100% local · no cloud · no telemetry"
    )
    st.sidebar.markdown(
        f'<div class="memex-footnote">{footer}</div>',
        unsafe_allow_html=True,
    )


# ── Chat ─────────────────────────────────────────────────────────────

def _chat_history(messages, max_turns: int = 6) -> list[dict[str, str]]:
    """Recent turns as [{'role','content'}] for conversational context."""
    turns = []
    for m in messages[-max_turns:]:
        if m["role"] == "user":
            turns.append({"role": "user", "content": m["content"]})
        else:
            turns.append({"role": "assistant", "content": m["response"].text})
    return turns


def _log_query(
    manifest: Manifest,
    graph: MemexGraph,
    filters: RetrievalFilters,
    model: str,
    latency_s: float,
    first_token_s: float | None,
) -> None:
    """Record one answered question for the Analytics page (timings, never text)."""
    chunks = graph.last_chunks
    try:
        manifest.log_query(
            intent=graph.last_intent,
            latency_s=latency_s,
            first_token_s=first_token_s,
            retrieval_s=graph.last_retrieval_s,
            chunks_used=len(chunks),
            top_score=max((chunk_relevance(c) for c in chunks), default=None),
            filtered=filters.active,
            model=model,
        )
    except Exception as e:
        # Analytics are a side channel; a failed write must never cost an answer.
        log.warning(f"Could not log query for analytics: {e}")


def _render_chat(
    graph: MemexGraph,
    manifest: Manifest,
    chats: ChatStore,
    indexer: BackgroundIndexer,
    filters: RetrievalFilters,
    model: str,
):
    max_hist    = ui_cfg.get("max_chat_history", 50)
    show_chunks = ui_cfg.get("show_source_chunks", True)

    if indexer.progress.running and not manifest.index_complete():
        render_indexing_banner()

    if not st.session_state.messages:
        render_empty_state()
    else:
        # Numbered from the start of the chat, so a message keeps its number (and
        # its buttons keep their keys) when older ones drop out of view.
        numbered = list(enumerate(st.session_state.messages))
        for number, msg in numbered[-max_hist:]:
            if msg["role"] == "user":
                render_user_message(msg["content"])
            else:
                render_assistant_message(msg["response"], key=f"msg{number}")
                if show_chunks and msg["response"].chunks:
                    render_source_chunks(msg["response"].chunks)

    # The filters' own note sits on the Chats tab, which may be closed.
    render_filter_note(filters)

    if st.session_state.chat_unsaved:
        st.warning("The last answer couldn't be saved. It will be gone after a refresh.")

    # A starter button on the empty state parks its text in `pending_query`
    # (st.chat_input can't be set programmatically), so treat that as typed
    # input. Popped, not read, so it fires exactly once.
    query = st.chat_input("Ask anything about your files…") or st.session_state.pop(
        "pending_query", None
    )

    if query:
        # History = prior turns only (before this new question).
        history = _chat_history(st.session_state.messages)
        st.session_state.messages.append({"role": "user", "content": query})
        render_user_message(query)

        # Stream the answer token-by-token, then show its sources.
        started = time.perf_counter()
        first_token_s: float | None = None

        def _timed_tokens():
            nonlocal first_token_s
            for token in graph.stream(query, history, filters):
                if first_token_s is None and token:
                    first_token_s = time.perf_counter() - started
                yield token

        with st.chat_message("assistant"):
            # Indexing waits, so it doesn't slow the answer down.
            with indexer.paused():
                answer_text = st.write_stream(_timed_tokens())
            elapsed = time.perf_counter() - started
            files = graph.last_files
            chunks = graph.last_chunks

            # Sources are drawn inline so they appear the moment streaming ends.
            # The answer itself is left as write_stream rendered it — the rerun
            # below immediately redraws it with [n] markers as citation chips.
            render_source_chips(files, key="latest")
            if show_chunks and chunks:
                render_source_chunks(chunks)

        response = SummarizerResponse(
            text=answer_text,
            sources=graph.last_sources,
            chunks=chunks,
            files=files,
            latency_s=elapsed,
            # Only credit the model when it wrote the answer.
            model=model if graph.last_intent == QueryIntent.CONTENT.value else None,
        )
        st.session_state.messages.append({"role": "assistant", "response": response})
        try:
            st.session_state.chat_id = chats.add_turn(st.session_state.chat_id, query, response)
            st.session_state.chat_unsaved = False
        except Exception as e:
            # The answer is already on screen; say it's unsaved, don't lose it.
            log.error(f"Could not save the chat: {e}")
            st.session_state.chat_unsaved = True
        _log_query(manifest, graph, filters, model, elapsed, first_token_s)
        st.rerun()


# ── Main ─────────────────────────────────────────────────────────────

def main():
    _init_session()

    # Show model setup if: first run, or user clicked "Change models"
    if not st.session_state.setup_complete or st.session_state.get("show_model_setup", False):
        # Seed the session with the configured models (.env, else config.yaml).
        default_llm, default_emb = get_selected_models()
        st.session_state.setdefault("llm_model",       default_llm)
        st.session_state.setdefault("embedding_model", default_emb)

        def _on_complete():
            llm, emb = get_selected_models()
            save_model_config(llm, emb)
            st.session_state.setup_complete = True
            st.session_state.show_model_setup = False

        render_model_setup(callback_on_complete=_on_complete)
        return

    # Normal app flow - wait for user to click "Launch Index"
    llm_model, embed_model = get_selected_models()

    # Models are chosen but indexing hasn't been started yet. This screen used to
    # tell the user to "click Launch Index" without offering the button — the
    # button only existed on the setup page — so it now carries its own.
    if not st.session_state.get("launch_index_requested", False):
        st.markdown(
            f"""
            <div class="memex-empty">
                <div class="memex-empty-icon">{BRAIN_IMG}</div>
                <div class="memex-empty-title">Ready to index</div>
                <div class="memex-empty-sub">
                    Memex will read your watched folders and build the search
                    index with <b>{llm_model}</b> and <b>{embed_model}</b>.<br/>
                    The first run takes a while, but you can ask questions
                    meanwhile. After that it stays up to date on its own.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        _, middle, _ = st.columns([2, 2, 2])
        with middle:
            if middle.button("Launch Index  →", type="primary", use_container_width=True):
                st.session_state["launch_index_requested"] = True
                st.rerun()
        return

    resources = init_resources(llm_model, embed_model)

    # Extract typed variables — Pylance loses type info when indexing a plain dict
    manifest:     Manifest     = resources["manifest"]      # type: ignore[assignment]
    vector_store: VectorStore  = resources["vector_store"]  # type: ignore[assignment]
    chunker:      Chunker      = resources["chunker"]       # type: ignore[assignment]
    embedder:     Embedder     = resources["embedder"]      # type: ignore[assignment]
    graph:        MemexGraph   = resources["graph"]         # type: ignore[assignment]
    chats:        ChatStore    = resources["chats"]         # type: ignore[assignment]

    if not st.session_state.indexing_done:
        start_indexing(manifest, vector_store, chunker, embedder)
        st.session_state.indexing_done = True
    indexer: BackgroundIndexer = _index_slot()["indexer"]

    # A refresh or restart starts a new session: pick up the latest chat again.
    if "chat_id" not in st.session_state:
        saved = chats.chats()
        _open_chat(chats, saved[0].id if saved else None)

    _render_left_half(manifest, vector_store, chunker, embedder, chats, indexer)

    # The chat beside it, on every tab. Its filters are read from state because
    # their widgets are only drawn while the Chats tab is open.
    filters = filters_from_state(st.session_state)
    _render_chat(graph, manifest, chats, indexer, filters, llm_model)


if __name__ == "__main__":
    main()
    finish_theme()   # after every widget is drawn (ui/theme.py)