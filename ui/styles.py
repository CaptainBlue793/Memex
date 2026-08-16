# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  ui/styles.py
#  Minimal CSS on top of Streamlit's built-in DARK theme.
#  We only:
#    1. hide Streamlit chrome + set content width
#    2. style the custom .memex-* HTML components (which Streamlit has no
#       equivalent for) using neutral colors that blend into default dark
#  All native widgets (buttons, chat input, tabs, sidebar, expanders) are left
#  to Streamlit's default dark theme — nothing overrides them.
# ─────────────────────────────────────────

MEMEX_CSS = """
<style>
/* Palette mirrors Streamlit's default dark theme so custom components blend in */
:root {
    --panel:         #262730;   /* Streamlit secondaryBackgroundColor */
    --surface-2:     #1a1d24;
    --border:        rgba(250, 250, 250, 0.14);
    --border-strong: rgba(250, 250, 250, 0.28);
    --heading:       #fafafa;
    --text:          #d5d8de;
    --text-dim:      #b4b9c3;
    --text-muted:    #949aa5;
    --text-faint:    #6b7079;
}

html, body, [class*="css"], [data-testid="stAppViewContainer"] {
    font-family: 'Inter', 'Segoe UI Variable Text', 'Segoe UI', system-ui,
                 -apple-system, 'Helvetica Neue', Arial, sans-serif;
}

/* Roomier answer text (Streamlit renders answers as plain markdown) */
[data-testid="stChatMessage"] p,
[data-testid="stChatMessage"] li {
    font-size: 1.02rem !important;
    line-height: 1.7 !important;
}

/* Hide Streamlit chrome */
#MainMenu, footer, header { visibility: hidden; }

/* Content width — wider column so the chat + source panels use the space.
   (900px was overriding the "wide" layout and centering everything narrowly.) */
.block-container {
    padding-top: 2rem !important;
    padding-bottom: 2rem !important;
    max-width: 1200px !important;
    padding-left: 3rem !important;
    padding-right: 3rem !important;
}

/* ── Sidebar logo ─────────────────────── */
.memex-logo { display: flex; align-items: center; gap: 10px; margin-bottom: 0.25rem; }
.memex-logo-icon { font-size: 1.4rem; }
.memex-logo-text { font-size: 1.5rem; font-weight: 800; letter-spacing: -0.03em; color: var(--heading); }
.memex-tagline {
    font-size: 0.7rem; color: var(--text-faint); letter-spacing: 0.08em;
    text-transform: uppercase; margin-bottom: 1.5rem; padding-left: 2px;
}

/* ── Sidebar metric cards ─────────────── */
/* Darker inset than the (#262730) sidebar + a visible border so the boxes
   actually stand out instead of blending into the sidebar. */
.memex-metric {
    background: #14161b; border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 10px; padding: 0.75rem 1rem; margin-bottom: 0.5rem;
}
.memex-metric-label {
    font-size: 0.65rem; color: #a8aeb8; text-transform: uppercase;
    letter-spacing: 0.08em; margin-bottom: 0.2rem;
}
.memex-metric-value { font-size: 1.7rem; font-weight: 700; color: var(--heading); line-height: 1.05; }
.memex-metric-row { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-bottom: 0.75rem; }

/* ── Status pill (standard semantic colors) ─────────── */
.memex-status {
    display: inline-flex; align-items: center; gap: 5px; font-size: 0.7rem;
    font-weight: 600; padding: 3px 10px; border-radius: 99px; letter-spacing: 0.04em;
}
.memex-status-ok   { background: #0e2a1a; color: #4ade80; border: 1px solid #14532d; }
.memex-status-busy { background: #2a2410; color: #facc15; border: 1px solid #4d3d12; }
.memex-status-err  { background: #2a1414; color: #f87171; border: 1px solid #4d1d1d; }

/* ── Sidebar section label ────────────── */
.memex-section {
    font-size: 0.72rem; color: var(--text-muted); text-transform: uppercase;
    letter-spacing: 0.1em; margin: 1.35rem 0 0.55rem; padding-left: 2px;
}

/* ── Main header ──────────────────────── */
.memex-header { margin-bottom: 1.5rem; }
.memex-title {
    font-size: 2.1rem; font-weight: 800; letter-spacing: -0.04em;
    color: var(--heading); margin: 0; line-height: 1.1;
}
.memex-subtitle { font-size: 0.95rem; color: var(--text-muted); margin-top: 0.4rem; }

/* ── Empty state ──────────────────────── */
.memex-empty { text-align: center; padding: 4rem 2rem; }
.memex-empty-icon { font-size: 3rem; margin-bottom: 1.1rem; opacity: 0.6; }
.memex-empty-title { font-size: 1.45rem; font-weight: 700; color: var(--text-dim); margin-bottom: 0.5rem; letter-spacing: -0.02em; }
.memex-empty-sub { font-size: 0.95rem; color: var(--text-muted); line-height: 1.7; max-width: 420px; margin: 0 auto; }

/* ── Source citation chips ────────────── */
.memex-sources { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 0.5rem; }
.memex-source-chip {
    display: inline-flex; align-items: center; gap: 4px; background: var(--panel);
    border: 1px solid var(--border); border-radius: 6px; padding: 2px 8px;
    font-size: 0.72rem; color: var(--text-muted); font-family: 'Fira Code', monospace;
}
.memex-source-chip:hover { border-color: var(--border-strong); color: var(--text); }

/* ── Source list (compact ranked relevance meters) ────── */
.memex-src-list { display: flex; flex-direction: column; gap: 7px; padding: 2px 0; }
.memex-src-row {
    display: grid;
    grid-template-columns: 16px minmax(0, 1fr) 110px 40px;
    align-items: center; gap: 12px;
    padding: 3px 4px; border-radius: 6px;
    transition: background 0.12s ease;
}
.memex-src-row:hover { background: rgba(255, 255, 255, 0.04); }
.memex-src-rank {
    color: var(--text-faint); font-size: 0.7rem; text-align: right;
    font-variant-numeric: tabular-nums;
}
.memex-src-name {
    color: var(--text); font-family: 'Fira Code', monospace; font-size: 0.78rem;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.memex-src-meter {
    position: relative; height: 6px; width: 100%;
    background: rgba(255, 255, 255, 0.09); border-radius: 99px; overflow: hidden;
}
.memex-src-fill {
    position: absolute; left: 0; top: 0; bottom: 0;
    background: linear-gradient(90deg, #6b7079, #b4b9c3); border-radius: 99px;
}
.memex-src-pct {
    color: var(--text-dim); font-size: 0.74rem; text-align: right;
    font-variant-numeric: tabular-nums;
}

/* ── Model setup page ─────────────────── */
.memex-setup-hero { text-align: center; padding: 2.5rem 1rem 2rem; }
.memex-setup-title { font-size: 2.6rem; font-weight: 800; letter-spacing: -0.05em; color: var(--heading); margin-bottom: 0.6rem; }
.memex-setup-sub { font-size: 0.98rem; color: var(--text-muted); max-width: 440px; margin: 0 auto; line-height: 1.65; }
.memex-step {
    background: var(--surface-2); border: 1px solid var(--border);
    border-radius: 12px; padding: 1.25rem 1.5rem; margin-bottom: 1rem;
}
.memex-step-num {
    font-size: 0.65rem; font-weight: 700; color: var(--text-dim);
    letter-spacing: 0.1em; text-transform: uppercase; margin-bottom: 0.3rem;
}
.memex-step-title { font-size: 1.15rem; font-weight: 700; color: var(--heading); margin-bottom: 0.25rem; }
.memex-step-sub { font-size: 0.8rem; color: var(--text-muted); }

/* ── Subtle scrollbar ─────────────────── */
::-webkit-scrollbar { width: 6px; height: 6px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: var(--border-strong); border-radius: 3px; }
</style>
"""


def inject_css():
    """Inject Memex CSS into the Streamlit page."""
    import streamlit as st
    st.markdown(MEMEX_CSS, unsafe_allow_html=True)
