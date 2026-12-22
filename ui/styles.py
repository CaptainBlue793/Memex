# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  ui/styles.py
#  CSS on top of Streamlit's own theme, in light or dark.
#
#  Design brief: "Nordic". Cool, crisp white with slate chrome and one calm
#  blue accent; the dark twin is deep navy. Minimalist: flat colour only, a
#  lot of breathing room, nothing shouts.
#
#  Three rules the rest of the file follows:
#    1. NO COLOUR IS WRITTEN HERE. Every colour comes from utils/palette.py:
#       root_css(mode) turns the palette into the :root variables, and the
#       rules below only read var(--…). tests/test_styles.py fails on a colour
#       literal in MEMEX_CSS. Streamlit's own widgets get the same palette
#       through utils.palette.streamlit_theme (ui/theme.py).
#    2. The tokens are named for their ROLE, not their value — --accent-*, not
#       --blue-*; --bg, not --paper — so both modes share every rule.
#       --accent-1 carries the most contrast against --bg and --accent-4 the
#       least, in either mode; --accent-3 is THE accent.
#    3. NO GRADIENTS. Titles and answer headings are flat --heading; the
#       header rule is a flat hairline. (The old dark "ink" theme ramped its
#       titles; a minimalist light theme reads better without.)
# ─────────────────────────────────────────

import streamlit as st

from utils.palette import palette

# The only :root variables that aren't colours.
LAYOUT_TOKENS: dict[str, str] = {"radius-sm": "8px", "radius": "12px"}

MEMEX_CSS = """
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

html, body, [class*="css"], [data-testid="stAppViewContainer"] {
    font-family: 'Inter', 'Segoe UI Variable Text', 'Segoe UI', system-ui,
                 -apple-system, 'Helvetica Neue', Arial, sans-serif;
    -webkit-font-smoothing: antialiased;
}

/* Hide Streamlit chrome */
#MainMenu, footer, header { visibility: hidden; }

/* ── Page frame ────────────────────────────
   Wide layout, but the column is capped so answer text keeps a readable
   measure instead of running the full width of a 27" monitor. */
.block-container {
    padding-top: 2.25rem !important;
    padding-bottom: 3rem !important;
    max-width: 1160px !important;
    padding-left: 3rem !important;
    padding-right: 3rem !important;
}

/* ── Body copy ─────────────────────────────
   Answers are plain markdown, so this is where answer typography is set. */
[data-testid="stChatMessage"] p,
[data-testid="stChatMessage"] li {
    font-size: 1.02rem !important;
    line-height: 1.75 !important;
    color: var(--text);
}
/* HEADERS — flat. Section headings the model emits inside an answer. */
[data-testid="stChatMessage"] h1,
[data-testid="stChatMessage"] h2,
[data-testid="stChatMessage"] h3 {
    letter-spacing: -0.015em;
    color: var(--heading);
}
[data-testid="stChatMessage"] h4,
[data-testid="stChatMessage"] h5,
[data-testid="stChatMessage"] h6 {
    color: var(--heading); letter-spacing: -0.01em;
}
[data-testid="stChatMessage"] a {
    color: var(--accent-3); text-decoration-thickness: 1px;
    text-underline-offset: 2px;
}
/* Inline code inside an answer — quiet tinted chip, not a loud block. */
[data-testid="stChatMessage"] code {
    font-family: 'Fira Code', ui-monospace, monospace;
    font-size: 0.86em; background: var(--panel);
    border: 1px solid var(--border); border-radius: 5px;
    padding: 0.05em 0.35em; color: var(--accent-2);
}
[data-testid="stChatMessage"] pre code {
    border: none; background: none; padding: 0; color: var(--text);
}
[data-testid="stChatMessage"] blockquote {
    border-left: 2px solid var(--accent-soft);
    padding-left: 1rem; color: var(--text-dim);
}
/* Tables turn up often in answers over spreadsheets and notes. */
[data-testid="stChatMessage"] table {
    border-collapse: collapse; font-size: 0.9rem;
}
[data-testid="stChatMessage"] th {
    background: var(--panel); color: var(--heading);
    font-weight: 600; text-align: left;
}
[data-testid="stChatMessage"] th,
[data-testid="stChatMessage"] td {
    border: 1px solid var(--border); padding: 0.4rem 0.7rem;
}

/* ── Brain logo ────────────────────────────
   The project logo, images/brain.png — the same artwork the README shows and
   the same file used as the browser-tab icon, so app, GitHub and tab all carry
   one mark. Served from ui/static/ by components._sync_logo_asset().

   Sized with `height: 1em`, so the font-size already set on each container
   drives it and there is one place per context to change the scale.

   It is full-colour artwork with black outlines, so unlike the rest of the UI
   it does NOT take the accent, and its outlines have little contrast against
   --bg. That is the trade for using the exact logo; the sizes below are set
   large enough that the pink/cyan fill carries the shape rather than the
   outline having to. */
.memex-brain {
    height: 1em; width: auto;
    display: inline-block; vertical-align: -0.15em;
}

/* ── Sidebar ───────────────────────────────
   A hairline divides it from the page; one step of surface tone on its own is
   too subtle to read as a separate region. */
[data-testid="stSidebar"] {
    border-right: 1px solid var(--border);
}
[data-testid="stSidebarUserContent"] {
    padding-top: 1.25rem;
}

/* ── The split: left half | chat ───────────
   The sidebar is the left half of the window. Streamlit sets its width inline
   (from the width the user last dragged it to, kept in localStorage) and caps
   it at 550px, so all three widths are forced. Only while it's open: collapsed,
   Streamlit's own rules slide it away. Below 768px Streamlit lays the sidebar
   over the page instead, and that stays as it is. */
@media (min-width: 768px) {
    section[data-testid="stSidebar"][aria-expanded="true"] {
        width: 50vw !important; min-width: 50vw !important; max-width: 50vw !important;
    }
    [data-testid="stSidebarUserContent"] {
        padding-left: 2rem; padding-right: 2rem;
    }
    /* Half a window is narrower than the page frame was designed for. */
    section[data-testid="stSidebar"][aria-expanded="true"] ~ section .block-container {
        padding-left: 2rem !important; padding-right: 2rem !important;
    }
}
/* The split is fixed at half and half: no drag handle on the sidebar's edge. */
section[data-testid="stSidebar"] div[style*="col-resize"] { display: none !important; }

/* ── Tab bar (Chats · Analytics · Settings) ─
   A horizontal radio, marked by .memex-tabs, drawn as tabs: no circles, a
   hairline under the row, and the open tab underlined in the accent. */
[data-testid="stVerticalBlock"] > .element-container:has(.memex-tabs) { display: none; }
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tabs) [role="radiogroup"] {
    gap: 0; flex-wrap: nowrap; width: 100%;
    border-bottom: 1px solid var(--border); margin-bottom: 0.4rem;
}
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tabs) label[data-baseweb="radio"] {
    margin: 0 0 -1px; padding: 0.45rem 1.1rem 0.55rem;
    border-bottom: 2px solid transparent; cursor: pointer;
}
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tabs) label[data-baseweb="radio"] > div:first-child {
    display: none;
}
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tabs) label[data-baseweb="radio"] p {
    color: var(--text-muted); font-weight: 600; font-size: 0.9rem;
}
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tabs) label[data-baseweb="radio"]:hover p {
    color: var(--text);
}
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tabs) label[data-baseweb="radio"]:has(input:checked) {
    border-bottom-color: var(--accent-3);
}
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tabs) label[data-baseweb="radio"]:has(input:checked) p {
    color: var(--accent-3);
}
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tabs) label[data-baseweb="radio"]:has(input:focus-visible) {
    outline: 2px solid var(--accent-3); outline-offset: -2px;
}

.memex-logo {
    display: flex; align-items: center; justify-content: center;
    gap: 9px; margin-bottom: 0.3rem;
}
/* Sidebar lockup: logo + wordmark on one line, so the logo is sized to the
   wordmark's cap height rather than to a hero scale. */
.memex-logo-icon { font-size: 1.75rem; line-height: 1; }
/* The wordmark takes the flat accent: the sidebar is chrome. */
.memex-logo-text {
    font-size: 1.5rem; font-weight: 800; letter-spacing: -0.03em;
    color: var(--accent-3);
}
.memex-tagline {
    font-size: 0.68rem; color: var(--text-faint); letter-spacing: 0.09em;
    text-transform: uppercase; margin-bottom: 1.35rem; text-align: center;
}

/* ── Sidebar section label ─────────────────
   Small maroon tick + uppercase label, the only structure the sidebar needs. */
.memex-section {
    font-size: 0.7rem; color: var(--text-muted); text-transform: uppercase;
    letter-spacing: 0.1em; font-weight: 600;
    margin: 1.6rem 0 0.6rem; padding-left: 10px; position: relative;
}
.memex-section::before {
    content: ""; position: absolute; left: 0; top: 50%;
    transform: translateY(-50%);
    width: 3px; height: 11px; border-radius: 2px;
    background: var(--accent-3);
}

/* ── Sidebar cards (metrics, model names) ──
   One surface step above the sidebar, so they read as raised without needing a
   heavy border. */
.memex-metric {
    background: var(--card);
    border: 1px solid var(--border);
    box-shadow: var(--shadow-sm);
    border-radius: var(--radius-sm);
    padding: 0.7rem 0.9rem; margin-bottom: 0.5rem;
}
.memex-metric-label {
    font-size: 0.63rem; color: var(--text-muted); text-transform: uppercase;
    letter-spacing: 0.08em; font-weight: 600; margin-bottom: 0.25rem;
}
.memex-metric-value {
    font-size: 1.6rem; font-weight: 700; line-height: 1.05;
    color: var(--accent-2); letter-spacing: -0.02em;
    font-variant-numeric: tabular-nums;
}
.memex-metric-row {
    display: grid; grid-template-columns: 1fr 1fr; gap: 8px;
    margin-bottom: 0.5rem;
}
/* Model id — long, so it truncates rather than wrapping the card open. */
.memex-model-name {
    font-size: 0.78rem; color: var(--text); font-weight: 600;
    font-family: 'Fira Code', ui-monospace, monospace;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}

/* ── Status pill ───────────────────────────*/
.memex-status {
    display: inline-flex; align-items: center; gap: 5px; font-size: 0.68rem;
    font-weight: 600; padding: 3px 10px; border-radius: 99px;
    letter-spacing: 0.03em; text-transform: capitalize;
}
.memex-status-ok   { background: var(--ok-bg);   color: var(--ok-fg);   border: 1px solid var(--ok-edge); }
.memex-status-busy { background: var(--busy-bg); color: var(--busy-fg); border: 1px solid var(--busy-edge); }
.memex-status-err  { background: var(--err-bg);  color: var(--err-fg);  border: 1px solid var(--err-edge); }

/* Micro-copy under a pill / at the foot of the sidebar. */
.memex-meta-line {
    font-size: 0.68rem; color: var(--text-faint); margin-top: 5px;
    font-variant-numeric: tabular-nums;
}
.memex-footnote {
    margin-top: 2rem; padding-top: 0.85rem;
    border-top: 1px solid var(--border);
    font-size: 0.65rem; color: var(--text-faint); letter-spacing: 0.02em;
}

/* ── Main header ───────────────────────────*/
.memex-header { margin-bottom: 1.75rem; text-align: center; }
/* Page header — 72px, close to the README's 96px lockup. */
.memex-mark { font-size: 4.5rem; line-height: 1; margin-bottom: 0.6rem; }
/* TITLE — flat */
.memex-title {
    font-size: 2.35rem; font-weight: 800; letter-spacing: -0.04em;
    line-height: 1.15; margin: 0 auto;
    color: var(--heading);
}
.memex-subtitle {
    font-size: 0.92rem; color: var(--text-muted); margin-top: 0.5rem;
}
/* HEADER rule — a flat hairline. */
.memex-header::after {
    content: ""; display: block; height: 1px; width: 200px;
    margin: 1.35rem auto 0; border-radius: 1px;
    background: var(--border);
}

/* ── Empty state ───────────────────────────*/
.memex-empty { text-align: center; padding: 3rem 2rem 1.5rem; }
.memex-empty-icon { font-size: 4rem; line-height: 1; margin-bottom: 1.1rem; }
/* TITLE — flat */
.memex-empty-title {
    font-size: 1.5rem; font-weight: 700; letter-spacing: -0.025em;
    margin: 0 auto 0.5rem;
    color: var(--heading);
}
.memex-empty-sub {
    font-size: 0.94rem; color: var(--text-muted); line-height: 1.7;
    max-width: 430px; margin: 0 auto;
}
/* ── Starter tiles ─────────────────────────
   Six questions in two rows of three under the empty state. Each column that
   holds a .memex-tile-kind label is drawn as a card; the button inside loses
   its own chrome, and its ::after is stretched over the whole card, so the
   entire tile is one click target. */
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tile-kind) {
    position: relative; gap: 0.2rem; height: 100%;
    background: var(--card); border: 1px solid var(--border);
    border-radius: var(--radius-sm); box-shadow: var(--shadow-sm);
    padding: 0.7rem 0.85rem 0.8rem;
    transition: border-color 0.12s ease, box-shadow 0.12s ease;
}
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tile-kind):hover,
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tile-kind):focus-within {
    border-color: var(--accent-3); box-shadow: var(--shadow-md);
}
.memex-tile-kind {
    font-size: 0.63rem; font-weight: 700; color: var(--accent-3);
    text-transform: uppercase; letter-spacing: 0.09em;
}
/* Streamlit pulls every markdown block up by 1rem; the label needs its height. */
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tile-kind) [data-testid="stMarkdownContainer"] {
    margin-bottom: 0 !important;
}
/* Tiles in a row share one height: stretch the wrappers between column and card. */
[data-testid="column"]:has(.memex-tile-kind) [data-testid="stVerticalBlockBorderWrapper"],
[data-testid="column"]:has(.memex-tile-kind) [data-testid="stVerticalBlockBorderWrapper"] > div {
    height: 100%;
}
/* Streamlit sizes each element to the column, ignoring the card's padding. */
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tile-kind) > .element-container,
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tile-kind) .stButton {
    width: 100% !important;
}
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tile-kind) .stButton > button {
    width: 100% !important;
}
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tile-kind) .element-container,
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tile-kind) .stButton,
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tile-kind) .stButton > div {
    position: static !important;
}
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tile-kind) .stButton > button {
    background: transparent !important; border: none !important;
    box-shadow: none !important; padding: 0; min-height: 0;
    justify-content: flex-start; text-align: left;
    color: var(--text) !important; font-weight: 500; line-height: 1.4;
}
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tile-kind) .stButton > button::after {
    content: ""; position: absolute; inset: 0; border-radius: var(--radius-sm);
}
[data-testid="stVerticalBlock"]:has(> .element-container .memex-tile-kind) .stButton > button:focus-visible {
    outline: none;
}

/* ── Chat turns ────────────────────────────
   The assistant answer sits flat on the page, like a document. The question
   above it gets a tinted card, so a long transcript still scans as Q/A without
   the chat-bubble look. */
[data-testid="stChatMessage"] {
    background: transparent;
    padding: 0.15rem 0 0.5rem;
    gap: 0.9rem;
}
[data-testid="stChatMessage"]:has([data-testid="chatAvatarIcon-user"]) {
    background: var(--accent-tint);
    border: 1px solid var(--accent-edge);
    border-radius: var(--radius);
    padding: 0.7rem 1.1rem;
    margin: 1.5rem 0 1.1rem;
}
[data-testid="stChatMessage"]:has([data-testid="chatAvatarIcon-user"]) p {
    font-weight: 500; color: var(--heading);
}
/* Streamlit's stock avatars are red/orange; bring them into the palette. */
[data-testid="chatAvatarIcon-user"] {
    background: var(--accent-3) !important; color: var(--on-accent) !important;
}
[data-testid="chatAvatarIcon-assistant"] {
    background: var(--card) !important; color: var(--accent-3) !important;
    border: 1px solid var(--border-strong);
}

/* ── Chat input ────────────────────────────
   The one control that should look raised — it's the main affordance. */
[data-testid="stBottom"] > div { background: var(--bg); }
[data-testid="stBottomBlockContainer"] {
    padding-bottom: 1.5rem; max-width: 1160px;
}
[data-testid="stChatInput"] {
    background: var(--card) !important;
    border: 1px solid var(--border-strong) !important;
    border-radius: var(--radius) !important;
    box-shadow: var(--shadow-md);
    transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
[data-testid="stChatInput"]:focus-within {
    border-color: var(--accent-3) !important;
    box-shadow: 0 0 0 3px var(--accent-glow);
}
[data-testid="stChatInputTextArea"] { color: var(--text) !important; }
[data-testid="stChatInputSubmitButton"] { color: var(--accent-3) !important; }

/* ── Source citation chips ─────────────────*/
/* Real buttons, so a click can open the file. Streamlit stacks widgets full
   width; the marker span picks out the one block to lay out as a row. */
[data-testid="stVerticalBlock"]:has(> .element-container .memex-open-files) {
    flex-direction: row; flex-wrap: wrap; gap: 6px; margin-top: 0.2rem;
}
[data-testid="stVerticalBlock"]:has(> .element-container .memex-open-files)
    > .element-container { width: auto !important; max-width: 100%; }
[data-testid="stVerticalBlock"] > .element-container:has(.memex-open-files) { display: none; }
[data-testid="stVerticalBlock"]:has(> .element-container .memex-open-files) .stButton {
    width: auto !important;
}
[data-testid="stVerticalBlock"]:has(> .element-container .memex-open-files) button {
    min-height: 0; padding: 3px 9px; border-radius: 6px;
    background: var(--card) !important;
    border-color: var(--border); color: var(--text-muted) !important;
}
[data-testid="stVerticalBlock"]:has(> .element-container .memex-open-files) button:hover {
    border-color: var(--accent-soft) !important; color: var(--accent-2) !important;
}
[data-testid="stVerticalBlock"]:has(> .element-container .memex-open-files) button p {
    font-size: 0.71rem !important; font-family: 'Fira Code', ui-monospace, monospace;
    overflow-wrap: anywhere;
}

/* ── Inline citation chips ─────────────────
   Superscript [n] markers the model emits, mapped to the ranked source list. */
.memex-cite {
    display: inline-block; min-width: 15px; margin-left: 2px;
    padding: 0 4px; border-radius: 4px;
    background: var(--accent-tint);
    border: 1px solid var(--accent-edge);
    color: var(--accent-2); font-size: 0.62rem; font-weight: 700;
    line-height: 1.45; text-align: center; vertical-align: super;
    font-variant-numeric: tabular-nums; cursor: help;
    transition: background 0.12s ease, border-color 0.12s ease;
}
.memex-cite:hover {
    background: var(--accent-faint); border-color: var(--accent-3);
}

/* ── Answer footer (latency · model · chunks) ───────── */
.memex-answer-meta {
    font-size: 0.7rem; color: var(--text-faint);
    font-variant-numeric: tabular-nums; padding-top: 0.7rem;
}
/* Streamlit 1.36's st.code can't soft-wrap on its own, so the copy popover
   would scroll sideways on a long answer. Wrap it here instead. */
[data-testid="stPopover"] pre, [data-testid="stPopover"] code {
    white-space: pre-wrap !important;
    word-break: break-word;
}

/* ── Active-filter badge ───────────────────*/
.memex-filter-active {
    margin-top: 0.7rem; padding: 6px 10px; border-radius: var(--radius-sm);
    background: var(--accent-tint); border: 1px solid var(--accent-edge);
    font-size: 0.68rem; color: var(--accent-2); line-height: 1.5;
}

/* ── Source list (ranked relevance meters) ─────────── */
.memex-src-list { display: flex; flex-direction: column; gap: 7px; padding: 2px 0; }
.memex-src-row {
    display: grid;
    grid-template-columns: 16px minmax(0, 1fr) 110px 40px;
    align-items: center; gap: 12px;
    padding: 4px 6px; border-radius: 6px;
    transition: background 0.12s ease;
}
.memex-src-row:hover { background: var(--accent-faint); }
.memex-src-rank {
    color: var(--text-faint); font-size: 0.7rem; text-align: right;
    font-variant-numeric: tabular-nums;
}
.memex-src-name {
    color: var(--text-dim); font-family: 'Fira Code', ui-monospace, monospace;
    font-size: 0.77rem;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.memex-src-folder {
    display: block; color: var(--text-faint); font-size: 0.66rem;
    overflow: hidden; text-overflow: ellipsis;
}
.memex-src-meter {
    position: relative; height: 6px; width: 100%;
    background: var(--track); border-radius: 99px; overflow: hidden;
}
.memex-src-fill {
    position: absolute; left: 0; top: 0; bottom: 0; border-radius: 99px;
    background: var(--accent-4);
}
.memex-src-pct {
    color: var(--text-muted); font-size: 0.73rem; text-align: right;
    font-variant-numeric: tabular-nums;
}

/* ── Analytics page ────────────────────────
   Values wear heading ink, not the accent: on a page of charts, colour is
   reserved for the data marks so a number never impersonates a series. */
.memex-stat-grid {
    display: grid; gap: 10px; margin-bottom: 0.5rem;
    grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
}
.memex-stat {
    background: var(--card); border: 1px solid var(--border);
    border-radius: var(--radius); padding: 0.9rem 1.05rem;
    box-shadow: var(--shadow-sm);
}
.memex-stat-label {
    font-size: 0.66rem; color: var(--text-muted); text-transform: uppercase;
    letter-spacing: 0.08em; font-weight: 600; margin-bottom: 0.35rem;
}
.memex-stat-value {
    font-size: 1.75rem; font-weight: 700; line-height: 1.05;
    color: var(--heading); letter-spacing: -0.02em;
}
.memex-stat-sub { font-size: 0.76rem; color: var(--text-muted); margin-top: 0.35rem; }
/* Page section heading — the sidebar's tick label, at page scale. */
.memex-page-section {
    font-size: 1.02rem; font-weight: 700; color: var(--heading);
    margin: 2.2rem 0 0.2rem; padding-left: 12px; position: relative;
}
.memex-page-section::before {
    content: ""; position: absolute; left: 0; top: 50%;
    transform: translateY(-50%);
    width: 3px; height: 14px; border-radius: 2px;
    background: var(--accent-3);
}
.memex-page-note { font-size: 0.82rem; color: var(--text-muted); margin-bottom: 0.8rem; }
.memex-chart-title {
    font-size: 0.82rem; font-weight: 600; color: var(--text-dim);
    margin: 0.4rem 0 0.1rem;
}
.memex-chart-empty {
    border: 1px dashed var(--border-strong); border-radius: var(--radius);
    color: var(--text-muted); font-size: 0.85rem; text-align: center;
    padding: 2.4rem 1rem; margin: 0.5rem 0 1rem;
}

/* ── Model setup page ──────────────────────*/
.memex-setup-hero { text-align: center; padding: 2.5rem 1rem 1.75rem; }
.memex-setup-mark { font-size: 4.5rem; line-height: 1; margin-bottom: 0.8rem; }
/* TITLE — flat */
.memex-setup-title {
    font-size: 2.6rem; font-weight: 800; letter-spacing: -0.045em;
    margin: 0 auto 0.6rem;
    color: var(--heading);
}
.memex-setup-sub {
    font-size: 0.96rem; color: var(--text-muted); max-width: 440px;
    margin: 0 auto; line-height: 1.65;
}
.memex-step {
    background: var(--card); border: 1px solid var(--border);
    box-shadow: var(--shadow-sm);
    border-radius: var(--radius); padding: 1.1rem 1.35rem; margin-bottom: 1.1rem;
}
.memex-step-num {
    font-size: 0.63rem; font-weight: 700; color: var(--accent-3);
    letter-spacing: 0.1em; text-transform: uppercase; margin-bottom: 0.35rem;
}
.memex-step-title {
    font-size: 1.12rem; font-weight: 700; color: var(--heading);
    margin-bottom: 0.2rem; letter-spacing: -0.015em;
}
.memex-step-sub { font-size: 0.79rem; color: var(--text-muted); }
.memex-hint {
    text-align: center; font-size: 0.8rem; color: var(--text-muted);
}

/* ── Native Streamlit widgets ──────────────
   Edge tinting isn't enough on its own: the stock widgets are grey-on-grey in
   either base, so their surfaces are pushed to --card and seated with the
   shared shadow tokens. */

/* Primary — solid accent (Launch Index, Install model). Note the label uses
   --on-accent, which is DARK in this theme — see the token's comment. */
.stButton > button[kind="primary"] {
    background: var(--accent-3); border: 1px solid var(--accent-3);
    color: var(--on-accent); font-weight: 600;
    border-radius: var(--radius-sm); box-shadow: var(--shadow-sm);
    transition: background 0.15s ease, box-shadow 0.15s ease;
}
.stButton > button[kind="primary"]:hover {
    background: var(--accent-2); border-color: var(--accent-2);
    color: var(--on-accent); box-shadow: var(--shadow-md);
}

/* Secondary — white card that picks up a maroon edge on hover. */
.stButton > button[kind="secondary"] {
    background: var(--card); border: 1px solid var(--border-strong);
    color: var(--text-dim); font-weight: 500;
    border-radius: var(--radius-sm); box-shadow: var(--shadow-sm);
    transition: border-color 0.12s ease, color 0.12s ease, box-shadow 0.12s ease;
}
.stButton > button[kind="secondary"]:hover {
    border-color: var(--accent-3); color: var(--accent-2);
    box-shadow: var(--shadow-md);
}
/* Sidebar actions read as a menu: full width, left-aligned. */
[data-testid="stSidebar"] .stButton > button {
    width: 100%; justify-content: flex-start;
}

/* Inputs / selects — raised surface, accent focus ring. */
[data-testid="stSidebar"] [data-baseweb="select"] > div,
[data-testid="stSidebar"] [data-baseweb="input"] > div,
.stTextInput [data-baseweb="input"] > div,
.stSelectbox [data-baseweb="select"] > div,
.stMultiSelect [data-baseweb="select"] > div {
    background: var(--card) !important;
    border-color: var(--border-strong) !important;
    border-radius: var(--radius-sm) !important;
}
[data-baseweb="select"] > div:focus-within,
[data-baseweb="input"] > div:focus-within {
    border-color: var(--accent-3) !important;
    box-shadow: 0 0 0 3px var(--accent-glow) !important;
}
/* Selected filter tags in the multiselects. */
.stMultiSelect [data-baseweb="tag"] {
    background: var(--accent-3) !important;
    color: var(--on-accent) !important; font-weight: 500;
    border-radius: 6px !important;
}
.stMultiSelect [data-baseweb="tag"] svg { fill: var(--on-accent) !important; }

/* Widget labels */
.stSelectbox label, .stMultiSelect label, .stTextInput label {
    font-size: 0.78rem !important; color: var(--text-muted) !important;
    font-weight: 500 !important;
}

/* Expander (the "N sources" panel) — hairline edge, one surface step up. */
[data-testid="stExpander"] details {
    background: var(--card);
    border: 1px solid var(--border) !important;
    border-radius: var(--radius-sm) !important;
    box-shadow: var(--shadow-sm);
}
[data-testid="stExpander"] summary { font-size: 0.82rem; color: var(--text-muted); }
[data-testid="stExpander"] summary:hover { color: var(--accent-2); }

/* Code blocks (st.code, fenced markdown) */
[data-testid="stCodeBlock"] pre, .stCodeBlock pre, pre {
    background: var(--panel) !important;
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    font-family: 'Fira Code', ui-monospace, monospace;
    font-size: 0.82rem;
}

/* Floating surfaces — select dropdowns, the Copy popover. These sit ABOVE the
   page, so they get the deepest shadow and the raised --card surface to
   separate them from the cards underneath. */
[data-baseweb="popover"] [role="listbox"],
[data-baseweb="menu"],
[data-testid="stPopoverBody"] {
    background: var(--card) !important;
    border: 1px solid var(--border) !important;
    border-radius: var(--radius-sm) !important;
    box-shadow: var(--shadow-lg) !important;
}
[data-baseweb="menu"] li:hover { background: var(--accent-faint) !important; }

/* Alerts (st.info / success / warning / error) — flat tints, no shadow. */
[data-testid="stAlert"] {
    border-radius: var(--radius-sm); border: 1px solid var(--border);
    box-shadow: none;
}

/* st.divider() — a hairline maroon rule rather than a grey line. */
[data-testid="stHorizontalBlock"] hr, hr {
    border: none; height: 1px;
    background: var(--border);
}

/* Spinners and progress take the accent. */
[data-testid="stSpinner"] > div { border-top-color: var(--accent-3) !important; }
[data-testid="stProgress"] > div > div > div > div { background: var(--accent-3); }

/* ── Subtle scrollbar ──────────────────────*/
::-webkit-scrollbar { width: 10px; height: 10px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb {
    background: var(--border-strong); border-radius: 99px;
    border: 3px solid var(--bg);   /* inset look — thumb floats in the gutter */
}
::-webkit-scrollbar-thumb:hover { background: var(--accent-soft); }
"""

_active_mode = "light"


def root_css(mode: str) -> str:
    """The :root block for `mode`: every palette colour, then the layout tokens."""
    tokens = {**palette(mode), **LAYOUT_TOKENS}
    body = "".join(f"    --{name}: {value};\n" for name, value in tokens.items())
    return ":root {\n" + body + "}\n"


def active_mode() -> str:
    """The mode of the CSS last injected into the page ("light" before any)."""
    return _active_mode


def css_token(name: str, mode: str | None = None) -> str:
    """
    A palette colour as a plain value, for code that can't read CSS variables
    (Altair chart specs). Defaults to the mode the page's CSS was injected in,
    so charts always match the page around them.
    """
    tokens = palette(mode or _active_mode)
    if name not in tokens:
        raise KeyError(f"No --{name} token in utils/palette.py")
    return tokens[name]


def inject_css(mode: str) -> None:
    """Inject Memex CSS, in `mode`'s colours, into the Streamlit page."""
    global _active_mode
    _active_mode = mode
    st.markdown("<style>\n" + root_css(mode) + MEMEX_CSS + "</style>", unsafe_allow_html=True)
