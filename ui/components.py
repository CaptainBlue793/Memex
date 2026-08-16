# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  ui/components.py
#  Reusable Streamlit UI components.
#  All styling via ui/styles.py.
# ─────────────────────────────────────────

import math
import streamlit as st
from pathlib import Path

from agents.query_agent import RetrievedChunk
from agents.summarizer import SummarizerResponse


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
        st.markdown(response.text)
        render_source_chips(response.sources)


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