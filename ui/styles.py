# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  ui/styles.py
#  CSS on top of Streamlit's built-in DARK theme.
#  We only:
#    1. hide Streamlit chrome + set content width
#    2. style the custom .memex-* HTML components (which Streamlit has no
#       equivalent for)
#    3. tint a few native widgets' edges and focus states with the accent
#  Everything else — widget surfaces, body copy, semantic status colours — is
#  left to Streamlit's default dark theme.
# ─────────────────────────────────────────

MEMEX_CSS = """
<style>
/* ── Bundled webfonts ─────────────────────
   Served from ui/static/ by Streamlit's static file server
   ([server] enableStaticServing in .streamlit/config.toml). Bundled rather
   than pulled from a CDN so Memex stays fully local and works offline.
   InterVariable is one file covering weights 100–900. */
@font-face {
    font-family: 'Inter';
    src: url('app/static/fonts/InterVariable.woff2') format('woff2');
    font-weight: 100 900;
    font-style: normal;
    font-display: swap;
}
@font-face {
    font-family: 'Fira Code';
    src: url('app/static/fonts/FiraCode-Regular.woff2') format('woff2');
    font-weight: 400;
    font-style: normal;
    font-display: swap;
}

/* Palette mirrors Streamlit's default dark theme so custom components blend in.
   On top of it sits a muted sage-green accent. Body copy stays neutral grey so
   answer text keeps its contrast. */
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

    /* ── Sage accent ── deep sage → pale sage */
    --sage-1:        #55684d;
    --sage-2:        #7d9670;
    --sage-3:        #9caf88;   /* the accent: everything non-title uses this */
    --sage-4:        #c2d0b0;
    --sage-soft:     rgba(156, 175, 136, 0.38);   /* borders */
    --sage-faint:    rgba(156, 175, 136, 0.10);   /* fills / hovers */
    --sage-glow:     rgba(156, 175, 136, 0.20);   /* shadows */
    --ink:           #171f11;                     /* text on a sage fill */

    /* GRADIENTS ARE FOR TITLES AND HEADERS ONLY. Everything else takes a flat
       colour from the scale above. The ramp starts at --sage-2 rather than
       --sage-1 so the opening letters stay legible on the dark background. */
    --sage-title:    linear-gradient(100deg, var(--sage-2), var(--sage-3),
                                     var(--sage-4));
}

/* Gradient TEXT technique, used only by the title/header rules below:
   background + background-clip:text + transparent text-fill. Each use also
   sets a solid `color` first, so a browser without background-clip:text
   renders a sage heading instead of an invisible one. */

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
.memex-logo {
    display: flex; align-items: center; justify-content: center;
    gap: 10px; margin-bottom: 0.3rem;
}
.memex-logo-icon {
    font-size: 1.45rem;
    color: var(--sage-3);
    filter: drop-shadow(0 0 6px var(--sage-glow));
}
/* TITLE — gradient */
.memex-logo-text {
    font-size: 1.55rem; font-weight: 800; letter-spacing: -0.03em;
    color: var(--sage-3);
    background: var(--sage-title);
    -webkit-background-clip: text;
    background-clip: text;
    -webkit-text-fill-color: transparent;
}
.memex-tagline {
    font-size: 0.7rem; color: var(--text-faint); letter-spacing: 0.08em;
    text-transform: uppercase; margin-bottom: 1.5rem; text-align: center;
}

/* ── Sidebar metric cards ─────────────── */
/* Darker inset than the (#262730) sidebar + a visible border so the boxes
   actually stand out instead of blending into the sidebar. */
.memex-metric {
    background: #14161b;
    border: 1px solid var(--sage-soft);
    border-radius: 10px; padding: 0.75rem 1rem; margin-bottom: 0.5rem;
}
.memex-metric-label {
    font-size: 0.65rem; color: #a8aeb8; text-transform: uppercase;
    letter-spacing: 0.08em; margin-bottom: 0.2rem;
}
.memex-metric-value {
    font-size: 1.7rem; font-weight: 700; line-height: 1.05;
    color: var(--sage-4);
}
.memex-metric-row { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-bottom: 0.75rem; }

/* ── Status pill (standard semantic colors) ─────────── */
/* Deliberately NOT themed — ok/busy/failed must stay green/yellow/red. */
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
    letter-spacing: 0.1em; margin: 1.35rem 0 0.55rem;
    padding-left: 9px; position: relative;
}
/* Small sage tick marking each section. */
.memex-section::before {
    content: ""; position: absolute; left: 0; top: 50%;
    transform: translateY(-50%);
    width: 3px; height: 11px; border-radius: 2px;
    background: var(--sage-3);
}

/* ── Main header ──────────────────────── */
.memex-header { margin-bottom: 1.5rem; text-align: center; }
/* TITLE — gradient */
.memex-title {
    font-size: 2.6rem; font-weight: 800; letter-spacing: -0.04em;
    margin: 0; line-height: 1.15;
    color: var(--sage-3);
    background: var(--sage-title);
    -webkit-background-clip: text;
    background-clip: text;
    -webkit-text-fill-color: transparent;
}
.memex-subtitle {
    font-size: 0.95rem; color: var(--text-muted); margin-top: 0.5rem;
}
/* HEADER rule — gradient, brightest at the centre, fading to nothing. */
.memex-header::after {
    content: ""; display: block; height: 2px; width: 190px;
    margin: 1rem auto 0; border-radius: 2px;
    background: linear-gradient(90deg, transparent, var(--sage-2),
                                var(--sage-4), var(--sage-2), transparent);
}

/* ── Empty state ──────────────────────── */
.memex-empty { text-align: center; padding: 4rem 2rem; }
.memex-empty-icon {
    font-size: 3rem; margin-bottom: 1.1rem;
    color: var(--sage-3);
    filter: drop-shadow(0 0 14px var(--sage-glow));
}
/* TITLE — gradient */
.memex-empty-title {
    font-size: 1.6rem; font-weight: 700; margin-bottom: 0.5rem;
    letter-spacing: -0.02em;
    color: var(--sage-3);
    background: var(--sage-title);
    -webkit-background-clip: text;
    background-clip: text;
    -webkit-text-fill-color: transparent;
}
.memex-empty-sub { font-size: 0.95rem; color: var(--text-muted); line-height: 1.7; max-width: 420px; margin: 0 auto; }

/* ── Source citation chips ────────────── */
.memex-sources { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 0.5rem; }
.memex-source-chip {
    display: inline-flex; align-items: center; gap: 4px; background: var(--panel);
    border: 1px solid var(--sage-soft); border-radius: 6px; padding: 2px 8px;
    font-size: 0.72rem; color: var(--text-muted); font-family: 'Fira Code', monospace;
    transition: color 0.12s ease, border-color 0.12s ease, box-shadow 0.12s ease;
}
.memex-source-chip:hover {
    border-color: var(--sage-3); color: var(--sage-4);
    box-shadow: 0 0 8px var(--sage-glow);
}

/* ── Inline citation chips ────────────────
   Superscript [n] markers the model emits, mapped to the ranked source list. */
.memex-cite {
    display: inline-block; min-width: 15px; margin-left: 2px;
    padding: 0 4px; border-radius: 4px;
    background: var(--sage-faint);
    border: 1px solid var(--sage-soft);
    color: var(--sage-4); font-size: 0.62rem; font-weight: 700;
    line-height: 1.45; text-align: center; vertical-align: super;
    font-variant-numeric: tabular-nums; cursor: help;
    transition: background 0.12s ease, box-shadow 0.12s ease;
}
.memex-cite:hover {
    background: rgba(156, 175, 136, 0.26);
    box-shadow: 0 0 7px var(--sage-glow);
}

/* ── Answer footer (latency · model · chunks) ───────── */
.memex-answer-meta {
    font-size: 0.7rem; color: var(--text-faint);
    font-variant-numeric: tabular-nums; padding-top: 0.55rem;
}
/* Streamlit 1.36's st.code can't soft-wrap on its own, so the copy popover
   would scroll sideways on a long answer. Wrap it here instead. */
[data-testid="stPopover"] pre, [data-testid="stPopover"] code {
    white-space: pre-wrap !important;
    word-break: break-word;
}

/* ── Active-filter badge ──────────────── */
.memex-filter-active {
    margin-top: 0.6rem; padding: 5px 9px; border-radius: 6px;
    background: var(--sage-faint);
    border: 1px solid var(--sage-soft);
    font-size: 0.68rem; color: var(--sage-4); line-height: 1.45;
}

/* ── Source list (compact ranked relevance meters) ────── */
.memex-src-list { display: flex; flex-direction: column; gap: 7px; padding: 2px 0; }
.memex-src-row {
    display: grid;
    grid-template-columns: 16px minmax(0, 1fr) 110px 40px;
    align-items: center; gap: 12px;
    padding: 3px 4px; border-radius: 6px;
    transition: background 0.12s ease;
}
.memex-src-row:hover { background: var(--sage-faint); }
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
    position: absolute; left: 0; top: 0; bottom: 0; border-radius: 99px;
    background: var(--sage-3);
}
.memex-src-pct {
    color: var(--text-dim); font-size: 0.74rem; text-align: right;
    font-variant-numeric: tabular-nums;
}

/* ── Model setup page ─────────────────── */
.memex-setup-hero { text-align: center; padding: 2.5rem 1rem 2rem; }
/* TITLE — gradient */
.memex-setup-title {
    font-size: 2.9rem; font-weight: 800; letter-spacing: -0.05em;
    margin-bottom: 0.6rem;
    color: var(--sage-3);
    background: var(--sage-title);
    -webkit-background-clip: text;
    background-clip: text;
    -webkit-text-fill-color: transparent;
}
.memex-setup-sub { font-size: 0.98rem; color: var(--text-muted); max-width: 440px; margin: 0 auto; line-height: 1.65; }
.memex-step {
    background: var(--surface-2);
    border: 1px solid var(--sage-soft);
    border-radius: 12px; padding: 1.25rem 1.5rem; margin-bottom: 1rem;
}
.memex-step-num {
    font-size: 0.65rem; font-weight: 700; color: var(--sage-3);
    letter-spacing: 0.1em; text-transform: uppercase; margin-bottom: 0.3rem;
}
.memex-step-title { font-size: 1.2rem; font-weight: 700; color: var(--heading); margin-bottom: 0.25rem; }
.memex-step-sub { font-size: 0.8rem; color: var(--text-muted); }

/* ── Subtle scrollbar ─────────────────── */
::-webkit-scrollbar { width: 6px; height: 6px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: var(--sage-1); border-radius: 3px; }

/* ── Native Streamlit widgets ─────────────
   Only the edges and focus states are tinted; the widgets keep their own dark
   surfaces so contrast stays where the base theme put it. */

/* Primary buttons (Launch Index, Install model); the rest stay neutral. */
.stButton > button[kind="primary"] {
    background: var(--sage-3); border: none; color: var(--ink); font-weight: 700;
    transition: box-shadow 0.15s ease, filter 0.15s ease;
}
.stButton > button[kind="primary"]:hover {
    filter: brightness(1.08);
    box-shadow: 0 0 16px var(--sage-glow);
    color: var(--ink);
}

/* Chat input lights up when focused. */
[data-testid="stChatInput"]:focus-within {
    border-color: var(--sage-3) !important;
    box-shadow: 0 0 12px var(--sage-glow);
}

/* Selected filter tags in the multiselects. */
.stMultiSelect [data-baseweb="tag"] {
    background: var(--sage-2) !important;
    color: var(--ink) !important; font-weight: 600;
}

/* Expander (the "N sources" panel) picks up a sage edge. */
[data-testid="stExpander"] details {
    border-color: var(--sage-soft) !important;
}

/* st.divider() — a flat sage rule rather than a grey line. */
[data-testid="stHorizontalBlock"] hr, hr {
    border: none; height: 1px;
    background: var(--sage-soft);
}
</style>
"""


def inject_css():
    """Inject Memex CSS into the Streamlit page."""
    import streamlit as st
    st.markdown(MEMEX_CSS, unsafe_allow_html=True)
