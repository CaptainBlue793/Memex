# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  ui/components.py
#  Reusable Streamlit UI components.
#  All styling via ui/styles.py.
# ─────────────────────────────────────────

import math
import re
import streamlit as st
from datetime import date, datetime, time, timedelta
from pathlib import Path

from agents.query_agent import RetrievalFilters, RetrievedChunk
from agents.summarizer import SummarizerResponse
from storage.manifest import Manifest


# ── Sidebar ────────────────────────────────

def render_sidebar_header() -> None:
    """Memex logo and tagline."""
    st.sidebar.markdown(
        """
        <div class="memex-logo">
            <span class="memex-logo-icon">◈</span>
            <span class="memex-logo-text">Memex</span>
        </div>
        <div class="memex-tagline">Your machine knows you</div>
        """,
        unsafe_allow_html=True,
    )


def render_index_status(stats: dict) -> None:
    """Index stats panel in sidebar."""
    total_files  = stats.get("total_files", 0)
    total_chunks = stats.get("total_chunks", 0)
    last_run     = stats.get("last_run_at")
    last_status  = stats.get("last_run_status", "unknown")
    last_indexed = stats.get("last_run_indexed", 0)

    # Metric cards
    st.sidebar.markdown(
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

    # Last run status
    if last_run:
        readable = last_run[:19].replace("T", " ")
        pill_class = {
            "completed": "memex-status-ok",
            "running":   "memex-status-busy",
            "failed":    "memex-status-err",
        }.get(last_status, "memex-status-err")
        icon = {"completed": "●", "running": "◌", "failed": "✕"}.get(last_status, "?")

        st.sidebar.markdown(
            f"""
            <span class="memex-status {pill_class}">{icon} {last_status}</span>
            <div style="font-size:0.68rem;color:#9aa0ab;margin-top:4px">
                {readable} · {last_indexed} files
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.sidebar.markdown(
            '<div style="font-size:0.75rem;color:#9aa0ab;margin-top:2px">No index run yet</div>',
            unsafe_allow_html=True,
        )


# ── Chat messages ──────────────────────────

def render_user_message(text: str) -> None:
    with st.chat_message("user"):
        st.markdown(text)


def render_assistant_message(response: SummarizerResponse) -> None:
    with st.chat_message("assistant"):
        render_answer_text(response.text, response.chunks)
        render_source_chips(response.sources)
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


def render_source_chips(sources: list[str]) -> None:
    """Row of source-file chips shown under an answer."""
    if not sources:
        return
    chips = "".join(
        f'<span class="memex-source-chip">{_ext_icon(src)} {Path(src).name}</span>'
        for src in sources
    )
    st.markdown(f'<div class="memex-sources">{chips}</div>', unsafe_allow_html=True)


# ── Source chunk expander ──────────────────

def _chunk_score(chunk: RetrievedChunk) -> float:
    """Return a 0–1 relevance score for a chunk.

    Prefer the cross-encoder rerank score; bge-reranker already outputs a 0–1
    probability, ms-marco outputs raw logits (so sigmoid those). Fall back to
    the cosine-distance similarity if the chunk was never re-ranked.
    """
    rs = chunk.rerank_score
    if rs is not None:
        return rs if 0.0 <= rs <= 1.0 else 1 / (1 + math.exp(-rs))
    return max(0.0, min(1.0, 1 - chunk.distance / 2))


def render_source_chunks(chunks: list[RetrievedChunk]) -> None:
    """Compact ranked list of the sources, each with a relevance meter."""
    if not chunks:
        return

    rows = []
    for i, chunk in enumerate(chunks, start=1):
        pct = round(_chunk_score(chunk) * 100)
        name = chunk.file_name
        # Snippet shown on hover (title attr) so the list stays compact but the
        # passage text isn't lost. Escape quotes/angle-brackets for the attribute.
        snippet = (
            chunk.text[:300]
            .replace("&", "&amp;").replace('"', "&quot;")
            .replace("<", "&lt;").replace(">", "&gt;")
        )
        tip = f"chunk {chunk.chunk_index} — {snippet}…"
        rows.append(
            f'<div class="memex-src-row" title="{tip}">'
            f'<span class="memex-src-rank">{i}</span>'
            f'<span class="memex-src-name">{_ext_icon(name)} {name}</span>'
            f'<span class="memex-src-meter">'
            f'<span class="memex-src-fill" style="width:{pct}%"></span></span>'
            f'<span class="memex-src-pct">{pct}%</span>'
            f'</div>'
        )

    with st.expander(f"{len(chunks)} sources", expanded=False):
        st.markdown(
            '<div class="memex-src-list">' + "".join(rows) + "</div>",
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


def render_filters(manifest: Manifest, total_files: int) -> RetrievalFilters:
    """
    Sidebar controls that narrow what retrieval is allowed to look at.

    Returns the filters to apply to the next query — a default (inactive)
    RetrievalFilters when nothing is selected.
    """
    st.sidebar.markdown(
        '<div class="memex-section">Search filters</div>',
        unsafe_allow_html=True,
    )

    extensions, folders = _facets(manifest, total_files)

    ext_choice = st.sidebar.multiselect(
        "File type",
        options=[ext for ext, _ in extensions],
        format_func=lambda e: f"{e}  ({dict(extensions)[e]:,})",
        placeholder="Any type",
        key="filter_extensions",
    )

    folder_choice = st.sidebar.multiselect(
        "Folder",
        options=[folder for folder, _ in folders],
        # Full paths are far too long for the sidebar; the value keeps the full
        # path so retrieval still matches on it, and only the label is shortened.
        format_func=lambda f: f"{_folder_label(f)}  ({dict(folders)[f]:,})",
        placeholder="Anywhere",
        key="filter_folders",
    )

    preset = st.sidebar.selectbox(
        "Modified",
        options=list(_DATE_PRESETS),
        key="filter_modified",
    )

    modified_after = None
    days = _DATE_PRESETS[preset]
    if days is not None:
        cutoff = date.today() - timedelta(days=days)
        # Compare against local midnight — RetrievalFilters holds a POSIX mtime.
        modified_after = datetime.combine(cutoff, time.min).timestamp()

    filters = RetrievalFilters(
        extensions=tuple(ext_choice),
        folders=tuple(folder_choice),
        modified_after=modified_after,
    )

    if filters.active:
        st.sidebar.markdown(
            f'<div class="memex-filter-active">Filtering · {filters.describe()}</div>',
            unsafe_allow_html=True,
        )

    return filters


# ── Empty state ────────────────────────────

def render_empty_state() -> None:
    st.markdown(
        """
        <div class="memex-empty">
            <div class="memex-empty-icon">◈</div>
            <div class="memex-empty-title">Ask anything about your files</div>
            <div class="memex-empty-sub">
                Memex has indexed your documents, notes, and code.<br/>
                Your entire knowledge base is one question away.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ── Indexing banner ────────────────────────

def render_indexing_banner() -> None:
    st.info(
        "Memex is indexing your files in the background. "
        "Answers may be incomplete until indexing finishes.",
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
        ".py":   "py",
        ".txt":  "txt",
        ".csv":  "csv",
        ".json": "json",
        ".js":   "js",
        ".ts":   "ts",
        ".html": "html",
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