# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  ui/components.py
#  Reusable Streamlit UI components.
#  All styling via ui/styles.py.
# ─────────────────────────────────────────

import html
import math
import re
import shutil
import streamlit as st
from collections.abc import Callable, Mapping
from datetime import date, datetime, time, timedelta
from pathlib import Path

from agents.query_agent import RetrievalFilters, RetrievedChunk
from agents.summarizer import SummarizerResponse
from ingestion.background import Progress
from storage.chat_store import Chat
from storage.manifest import Manifest
from utils.open_file import open_file


# ── Logo asset ─────────────────────────────

# The logo is images/brain.png — the same file the README shows and the same one
# used as the browser-tab icon, so the app, GitHub and the tab all carry one
# mark. images/ is the canonical location; Streamlit will only serve files out
# of ui/static/, so a copy is kept there and refreshed whenever the canonical
# file changes. Serving it (rather than inlining it as a base64 data URI) means
# the browser caches it once instead of re-receiving ~64 KB on every rerun —
# the same reasoning behind bundling the webfonts as files.
_ROOT      = Path(__file__).resolve().parents[1]
_LOGO_SRC  = _ROOT / "images" / "brain.png"
_LOGO_DST  = _ROOT / "ui" / "static" / "brain.png"
LOGO_URL   = "app/static/brain.png"

# Relative, so it also resolves when Streamlit runs under a baseUrlPath.
BRAIN_IMG  = f'<img class="memex-brain" src="{LOGO_URL}" alt="Memex logo">'


def _sync_logo_asset() -> None:
    """Copy images/brain.png into ui/static/ when it's missing or out of date.

    Keeps one source of truth: replacing the logo in images/ is enough, and the
    served copy catches up on the next run instead of silently going stale.
    """
    if not _LOGO_SRC.is_file():
        return
    src = _LOGO_SRC.stat()
    if (not _LOGO_DST.is_file()
            or _LOGO_DST.stat().st_size != src.st_size
            or _LOGO_DST.stat().st_mtime < src.st_mtime):
        _LOGO_DST.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(_LOGO_SRC, _LOGO_DST)


_sync_logo_asset()


# ── Sidebar ────────────────────────────────

def render_sidebar_header() -> None:
    """Memex logo and tagline."""
    st.sidebar.markdown(
        f"""
        <div class="memex-logo">
            <span class="memex-logo-icon">{BRAIN_IMG}</span>
            <span class="memex-logo-text">Memex</span>
        </div>
        <div class="memex-tagline">Your machine knows you</div>
        """,
        unsafe_allow_html=True,
    )


def render_index_status(stats: dict, progress: Progress) -> None:
    """Index stats, and how far the current run is. Draws where it's called."""
    total_files  = stats.get("total_files", 0)
    total_chunks = stats.get("total_chunks", 0)
    last_run     = stats.get("last_run_at")
    last_status  = stats.get("last_run_status", "unknown")
    last_indexed = stats.get("last_run_indexed", 0)

    # Metric cards
    st.markdown(
        f"""
        <div class="memex-section">Index</div>
        <div class="memex-metric-row">
            <div class="memex-metric">
                <div class="memex-metric-label">Files</div>
                <div class="memex-metric-value">{total_files:,}</div>
            </div>
            <div class="memex-metric">
                <div class="memex-metric-label">Chunks</div>
                <div class="memex-metric-value">{total_chunks:,}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if progress.running:
        if progress.total:
            st.progress(progress.done / progress.total)
            line = f"Reading files · {progress.done:,} of {progress.total:,}"
        else:
            line = "Looking for files…"
        st.markdown(f'<div class="memex-meta-line">{line}</div>', unsafe_allow_html=True)
        return

    # Last run status
    if last_run:
        readable = last_run[:19].replace("T", " ")
        pill_class = {
            "completed": "memex-status-ok",
            "running":   "memex-status-busy",
            "interrupted": "memex-status-busy",
            "failed":    "memex-status-err",
        }.get(last_status, "memex-status-err")
        icon = {
            "completed": "●", "running": "◌", "interrupted": "◌", "failed": "✕",
        }.get(last_status, "?")

        st.markdown(
            f"""
            <span class="memex-status {pill_class}">{icon} {last_status}</span>
            <div class="memex-meta-line">{readable} · {last_indexed} files</div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            '<div class="memex-meta-line">No index run yet</div>',
            unsafe_allow_html=True,
        )


# ── Saved chats (sidebar) ──────────────────

_RECENT_CHATS = 5       # shown directly; the rest sit behind "Older chats"
_CHAT_TITLE_CHARS = 30  # what fits on one line of the sidebar


def render_chat_list(
    chats: list[Chat],
    current_id: int | None,
    on_open: Callable[[int | None], None],
) -> None:
    """'New chat' and the saved chats. `on_open` gets a chat id, or None for a new chat."""
    st.sidebar.markdown('<div class="memex-section">Chats</div>', unsafe_allow_html=True)
    st.sidebar.button("＋  New chat", key="new_chat", on_click=on_open, args=(None,))

    def _row(chat: Chat) -> None:
        title = chat.title
        if len(title) > _CHAT_TITLE_CHARS:
            title = title[:_CHAT_TITLE_CHARS].rstrip() + "…"
        marker = "▸ " if chat.id == current_id else ""
        st.button(marker + _escape_markdown(title), key=f"chat_{chat.id}",
                  on_click=on_open, args=(chat.id,))

    with st.sidebar:
        for chat in chats[:_RECENT_CHATS]:
            _row(chat)
        older = chats[_RECENT_CHATS:]
        if older:
            with st.expander(f"Older chats ({len(older)})"):
                for chat in older:
                    _row(chat)
        # Keeps the next button from looking like one more chat.
        st.markdown("<br/>", unsafe_allow_html=True)


# ── Chat messages ──────────────────────────

def render_user_message(text: str) -> None:
    with st.chat_message("user"):
        st.markdown(text)


def render_assistant_message(response: SummarizerResponse, key: str) -> None:
    """`key` has to be unique to the message: its source buttons are named after it."""
    with st.chat_message("assistant"):
        render_answer_text(response.text, response.chunks)
        render_source_chips(response.files, key)
        render_answer_meta(response)


# ── Inline citations ───────────────────────

# A fenced block or an inline code span. Citation markers inside code are left
# alone — `arr[0]` is indexing, not a source reference.
_CODE_SPAN_RE = re.compile(r"```.*?```|`[^`\n]*`", re.DOTALL)

# [3] or [3, 7] / [3; 7]. The negative lookahead skips markdown links, where
# the bracket is followed by the URL in parentheses.
_CITATION_RE = re.compile(r"\[(\d+(?:\s*[,;]\s*\d+)*)\](?!\()")


def linkify_citations(text: str, chunks: list[RetrievedChunk]) -> str:
    """
    Turn the model's [n] source markers into superscript citation chips.

    `n` indexes the numbered context blocks the Summarizer built, which are in
    the same order as `chunks` — so chunk n-1 supplies the file name shown on
    hover. Numbers outside that range are left as literal text rather than
    rendered as a citation that points nowhere.
    """
    if not chunks:
        return text

    def _chip(match: re.Match) -> str:
        numbers = [int(n) for n in re.findall(r"\d+", match.group(1))]
        valid = [n for n in numbers if 1 <= n <= len(chunks)]
        if not valid:
            return match.group(0)
        return "".join(
            f'<sup class="memex-cite" title="{chunks[n - 1].file_name}">{n}</sup>'
            for n in valid
        )

    # Walk the code spans, substituting only in the gaps between them.
    out: list[str] = []
    cursor = 0
    for code in _CODE_SPAN_RE.finditer(text):
        out.append(_CITATION_RE.sub(_chip, text[cursor:code.start()]))
        out.append(code.group(0))
        cursor = code.end()
    out.append(_CITATION_RE.sub(_chip, text[cursor:]))
    return "".join(out)


def render_answer_text(text: str, chunks: list[RetrievedChunk]) -> None:
    """Render an answer with its [n] markers as citation chips."""
    st.markdown(linkify_citations(text, chunks), unsafe_allow_html=True)


# ── Answer footer ──────────────────────────

def render_answer_meta(response: SummarizerResponse) -> None:
    """Latency / model / chunk count under an answer, plus a copy affordance."""
    bits = []
    if response.latency_s is not None:
        bits.append(f"{response.latency_s:.1f}s")
    if response.model:
        bits.append(response.model)
    if response.chunks:
        n = len(response.chunks)
        bits.append(f"{n} chunk{'s' if n != 1 else ''}")
    if not bits:
        return

    meta_col, copy_col = st.columns([5, 1])
    with meta_col:
        st.markdown(
            '<div class="memex-answer-meta">' + " · ".join(bits) + "</div>",
            unsafe_allow_html=True,
        )
    with copy_col:
        # st.code ships a native copy button, which works inside Streamlit's
        # sandbox where a hand-rolled clipboard handler in injected HTML does not.
        # Streamlit 1.36 has no wrap_lines arg, so styles.py soft-wraps any <pre>
        # inside a popover instead of letting the answer scroll sideways.
        with st.popover("Copy", use_container_width=True):
            st.code(response.text, language=None)


def file_labels(files: list[str]) -> list[str]:
    """File names, with the folder in front where two files share a name."""
    names = [Path(f).name for f in files]
    return [
        f"{Path(f).parent.name}/{name}" if names.count(name) > 1 else name
        for f, name in zip(files, names)
    ]


def _escape_markdown(text: str) -> str:
    """Button labels are markdown, where __init__.py would turn bold."""
    return re.sub(r"([^\w\s])|(_)", r"\\\g<0>", text)


def _open_source(path: str) -> None:
    """Click handler: open the file and say what happened."""
    name = _escape_markdown(Path(path).name)
    try:
        opened = open_file(path)
    except FileNotFoundError:
        st.toast(f"{name} isn't there any more. It may have been moved or deleted.")
    except OSError:
        st.toast(f"Couldn't open {name}. This computer may have no program for it.")
    else:
        st.toast(f"Opened {name}" if opened else f"Showing {name} in its folder")


def render_source_chips(files: list[str], key: str) -> None:
    """Row of source-file chips under an answer. Clicking one opens the file."""
    if not files:
        return
    with st.container():
        # styles.py lays out any block holding this marker as a row of chips.
        st.markdown('<span class="memex-open-files"></span>', unsafe_allow_html=True)
        for i, (path, label) in enumerate(zip(files, file_labels(files))):
            st.button(
                _escape_markdown(label),
                key=f"open_{key}_{i}",
                help="`" + path.replace("`", "'") + "`",
                on_click=_open_source,
                args=(path,),
            )


# ── Source chunk expander ──────────────────

def chunk_relevance(chunk: RetrievedChunk) -> float:
    """Return a 0–1 relevance score for a chunk.

    Prefer the cross-encoder rerank score; bge-reranker already outputs a 0–1
    probability, ms-marco outputs raw logits (so sigmoid those). Fall back to
    the cosine-distance similarity if the chunk was never re-ranked.
    """
    rs = chunk.rerank_score
    if rs is not None:
        return rs if 0.0 <= rs <= 1.0 else 1 / (1 + math.exp(-rs))
    return max(0.0, min(1.0, 1 - chunk.distance / 2))


def source_rows(chunks: list[RetrievedChunk]) -> str:
    """HTML for the ranked source list: name, folder and a relevance meter each."""
    rows = []
    for i, chunk in enumerate(chunks, start=1):
        pct = round(chunk_relevance(chunk) * 100)
        name = html.escape(chunk.file_name)
        folder = html.escape(str(Path(chunk.file_path).parent)) if chunk.file_path else ""
        # Snippet shown on hover (title attr) so the list stays compact but the
        # passage text isn't lost. Escape quotes/angle-brackets for the attribute.
        # On one line: a blank line would end the HTML block, and the rest of the
        # list would spill onto the page as text.
        snippet = html.escape(" ".join(chunk.text[:300].split()))
        tip = f"chunk {chunk.chunk_index} — {snippet}…"
        rows.append(
            f'<div class="memex-src-row" title="{tip}">'
            f'<span class="memex-src-rank">{i}</span>'
            f'<span class="memex-src-name">{_ext_icon(chunk.file_name)} {name}'
            f'<span class="memex-src-folder">{folder}</span></span>'
            f'<span class="memex-src-meter">'
            f'<span class="memex-src-fill" style="width:{pct}%"></span></span>'
            f'<span class="memex-src-pct">{pct}%</span>'
            f'</div>'
        )

    return "".join(rows)


def render_source_chunks(chunks: list[RetrievedChunk]) -> None:
    """Compact ranked list of the sources, each with a relevance meter."""
    if not chunks:
        return
    with st.expander(f"{len(chunks)} sources", expanded=False):
        st.markdown(
            '<div class="memex-src-list">' + source_rows(chunks) + "</div>",
            unsafe_allow_html=True,
        )


# ── Retrieval filters (sidebar) ────────────

# Labels for the "modified since" picker, in the order they're offered.
_DATE_PRESETS: dict[str, int | None] = {
    "Any time":     None,
    "Past week":    7,
    "Past month":   30,
    "Past year":    365,
}


def _folder_label(path: str) -> str:
    """
    Shorten a folder path to something that fits the sidebar but stays unique
    enough to tell apart. Leaf names alone collide constantly in a real index
    (several unrelated '.../rules' directories), so the parent rides along.
    """
    parts = Path(path).parts
    if len(parts) <= 1:
        return path
    return "/".join(parts[-2:])


@st.cache_data(show_spinner=False, ttl=300)
def _facets(_manifest: Manifest, index_size: int) -> tuple[list, list]:
    """
    Extension and folder facets for the filter widgets.

    `index_size` is a real cache key (the manifest is excluded by its underscore),
    so the facets refresh when the index grows instead of going stale; the TTL
    catches same-size churn from the watcher.
    """
    return _manifest.distinct_extensions(), _manifest.distinct_folders()


def filters_from_state(
    state: Mapping[str, object], today: date | None = None
) -> RetrievalFilters:
    """
    The filters to apply to the next question, read from the filter widgets'
    keys in session state. Read from state, not from the widgets, because the
    widgets sit on the Chats tab and the chat beside them must stay filtered
    while another tab is open. A missing key means that filter isn't set.
    """
    modified_after = None
    days = _DATE_PRESETS.get(str(state.get("filter_modified", "Any time")))
    if days is not None:
        cutoff = (today or date.today()) - timedelta(days=days)
        # Compare against local midnight — RetrievalFilters holds a POSIX mtime.
        modified_after = datetime.combine(cutoff, time.min).timestamp()

    return RetrievalFilters(
        extensions=tuple(state.get("filter_extensions") or ()),
        folders=tuple(state.get("filter_folders") or ()),
        modified_after=modified_after,
    )


def render_filter_note(filters: RetrievalFilters) -> None:
    """One line saying the search is narrowed, drawn where it's called."""
    if filters.active:
        st.markdown(
            f'<div class="memex-filter-active">Filtering · {html.escape(filters.describe())}</div>',
            unsafe_allow_html=True,
        )


def render_filters(manifest: Manifest, total_files: int) -> None:
    """
    Sidebar controls that narrow what retrieval is allowed to look at.

    Only draws them: what they select is read back with filters_from_state.
    """
    st.sidebar.markdown(
        '<div class="memex-section">Search filters</div>',
        unsafe_allow_html=True,
    )

    extensions, folders = _facets(manifest, total_files)

    st.sidebar.multiselect(
        "File type",
        options=[ext for ext, _ in extensions],
        format_func=lambda e: f"{e}  ({dict(extensions)[e]:,})",
        placeholder="Any type",
        key="filter_extensions",
    )

    st.sidebar.multiselect(
        "Folder",
        options=[folder for folder, _ in folders],
        # Full paths are far too long for the sidebar; the value keeps the full
        # path so retrieval still matches on it, and only the label is shortened.
        format_func=lambda f: f"{_folder_label(f)}  ({dict(folders)[f]:,})",
        placeholder="Anywhere",
        key="filter_folders",
    )

    st.sidebar.selectbox(
        "Modified",
        options=list(_DATE_PRESETS),
        key="filter_modified",
    )

    with st.sidebar:
        render_filter_note(filters_from_state(st.session_state))


# ── Empty state ────────────────────────────

# The six questions people tend to ask first when they try a system like this,
# as (kind, question). Each has an answer that works on anyone's files: see
# agents/router.py (projects, recent work, file types, counts), the file
# finder (Find) and the help reply. Two rows of three.
STARTER_QUESTIONS: tuple[tuple[str, str], ...] = (
    ("Projects",   "How many projects do I have?"),
    ("Recent",     "What have I been working on lately?"),
    ("File types", "What kinds of files do I have?"),
    ("Count",      "How many PDFs do I have?"),
    ("Find",       "Where is my resume file?"),
    ("Help",       "What can you do?"),
)
_TILES_PER_ROW = 3


def render_empty_state() -> None:
    """
    Title plus six one-click starter tiles.

    A tile parks its question in `pending_query`; the chat loop picks that up
    on the rerun and answers it as if it had been typed. `st.chat_input` can't
    be written to programmatically, so the value has to travel via session
    state rather than being pushed into the box.
    """
    st.markdown(
        """
        <div class="memex-empty">
            <div class="memex-empty-title">Ask anything about your files</div>
            <div class="memex-empty-sub">
                Memex answers from your own documents, notes, and code.<br/>
                Your entire knowledge base is one question away.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    for row in range(0, len(STARTER_QUESTIONS), _TILES_PER_ROW):
        for i, col in enumerate(st.columns(_TILES_PER_ROW), start=row):
            kind, question = STARTER_QUESTIONS[i]
            with col:
                # styles.py turns the column holding this label into the tile.
                st.markdown(f'<div class="memex-tile-kind">{kind}</div>',
                            unsafe_allow_html=True)
                if st.button(question, key=f"starter_{i}", use_container_width=True):
                    st.session_state["pending_query"] = question
                    st.rerun()


# ── Indexing banner ────────────────────────

def render_indexing_banner() -> None:
    st.info(
        "Memex is still reading your files, newest first. You can ask questions now, "
        "but answers may miss files it hasn't reached yet. Progress is in Settings.",
        icon="⏳",
    )


# ── Helpers ────────────────────────────────

def _ext_icon(filename: str) -> str:
    """Return a short label for the file type."""
    ext = Path(filename).suffix.lower()
    return {
        ".pdf":  "pdf",
        ".md":   "md",
        ".docx": "doc",
        ".doc":  "doc",
        ".pptx": "ppt",
        ".xlsx": "xls",
        ".xlsm": "xls",
        ".ipynb": "nb",
        ".py":   "py",
        ".txt":  "txt",
        ".csv":  "csv",
        ".json": "json",
        ".js":   "js",
        ".ts":   "ts",
        ".html": "html",
        ".png":  "img",
        ".jpg":  "img",
        ".jpeg": "img",
        ".tif":  "img",
        ".tiff": "img",
        ".bmp":  "img",
        ".webp": "img",
    }.get(ext, "file")


def _lang_for_ext(ext: str) -> str:
    return {
        ".py":   "python",
        ".js":   "javascript",
        ".ts":   "typescript",
        ".json": "json",
        ".yaml": "yaml",
        ".yml":  "yaml",
        ".html": "html",
        ".md":   "markdown",
    }.get(ext.lower(), "text")