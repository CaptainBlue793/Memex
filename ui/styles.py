# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  ui/styles.py
#  CSS on top of Streamlit's built-in DARK theme.
#
#  Design brief: "ink". A true-black ground, slate surfaces that step lighter as
#  they rise, one bright turquoise accent, and a lot of breathing room. High
#  contrast; nothing shouts.
#
#  Three rules the rest of the file follows:
#    1. GRADIENTS ARE FOR MAIN-PAGE TITLES AND HEADERS ONLY. Every other
#       element takes a flat colour from the accent scale. Exactly four rules
#       carry --accent-title: .memex-title, .memex-empty-title,
#       .memex-setup-title, and the stChatMessage h1/h2/h3 answer headings.
#       (.memex-header::after is a fifth gradient, but a decorative rule with
#       its own ramp rather than the title one.) The SIDEBAR is chrome and
#       stays flat — the logo included. Any gradient-TEXT rule also needs
#       `width: fit-content`, or the ramp spreads across the whole block and
#       the glyphs sample a slice of it too thin to read as a gradient.
#    2. All colour lives in the :root block below — the accent gets re-themed
#       often, so no rule further down hard-codes a hex value. That discipline
#       is what made the light→dark flip a single-block edit: every rule below
#       reads tokens, so none of them had to change.
#    3. The tokens are named for their ROLE, not their value — --accent-*, not
#       --maroon-*; --bg, not --paper. The hue has changed six times and the
#       base has flipped twice, and role names survive both.
#
#  The tokens --bg / --panel / --text / --accent-3 are duplicated in
#  .streamlit/config.toml so the native widgets match; change both together.
# ─────────────────────────────────────────

import re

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

:root {
    /* ── Surfaces ── true black ground, each step LIGHTER than the last.
       Elevation inverts in dark mode: a raised surface is lighter than what it
       sits on, so --bg < --panel < --card.
       These were warm red-leaning greys to echo the accent, but against a pure
       black ground they read brown/muddy rather than neutral, so the chrome is
       now a COOL blue-grey (slate). Slate chrome + a turquoise accent is the
       whole colour story: near-neutral surfaces, one saturated accent. Slate
       and turquoise are neighbours on the wheel, so the accent earns its
       separation through saturation and lightness, not hue. */
    --bg:            #000000;   /* Streamlit backgroundColor */
    --panel:         #161b22;   /* Streamlit secondaryBackgroundColor (sidebar) */
    --card:          #1d242d;   /* raised: cards, inputs, chips */
    --track:         #29323d;   /* empty meter / slider troughs */
    --border:        #2e3843;   /* hairline */
    --border-strong: #43505f;

    /* On a dark ground a shadow can't be a soft grey wash — only near-black at
       the edge of a lighter surface reads as depth. The lighter --card is doing
       most of the elevation work now; these just seat it. */
    --shadow-sm:     0 1px 2px rgba(0, 0, 0, 0.35);
    --shadow-md:     0 2px 10px rgba(0, 0, 0, 0.45);
    --shadow-lg:     0 10px 32px rgba(0, 0, 0, 0.55);

    --radius-sm:     8px;
    --radius:        12px;

    /* ── Ink ── near-white down to a mid grey. Cooled to match the slate
       surfaces: these were warm greys chosen for the old red-leaning chrome,
       and left warm they read faintly pink on slate. Ratios measured against
       every surface; each step clears AA for small text, so any of them is
       safe even at 0.65rem. --text-faint is the floor; don't go dimmer (the
       ranked-source list puts it on --card, the least forgiving surface). */
    --heading:       #f3f5f7;
    --text:          #dfe4e9;
    --text-dim:      #bec6ce;
    --text-muted:    #9da6b0;
    --text-faint:    #86909a;

    /* ── Turquoise accent ── aqua, light-first for a dark ground.
       The ROLE ordering is what the rules below depend on: --accent-1 carries
       the most contrast, --accent-4 the least. Keep that and a re-theme stays
       a pure value swap — this hue change touched nothing outside :root.
       Turquoise is a cool hue on cool slate chrome, so --accent-3 is kept
       saturated and bright; a muted teal would sink into the surfaces.
       --accent-3 is THE accent: anything that isn't a title uses it flat. */
    --accent-1:      #a7f3e6;   /* lightest — gradient start */
    --accent-2:      #5fdccb;
    --accent-3:      #2ecdb8;   /* text, icons, and as a button fill */
    --accent-4:      #14a294;   /* decorative fills (meters, bars) */
    --accent-soft:   rgba(46, 205, 184, 0.38);  /* borders */
    --accent-faint:  rgba(46, 205, 184, 0.10);  /* hovers */
    --accent-tint:   #0f2a28;                   /* solid tinted fill */
    --accent-edge:   #1d4a45;                   /* border for a tinted fill */
    --accent-glow:   rgba(46, 205, 184, 0.25);  /* focus rings */
    /* FLIPPED with the base: the accent is now a LIGHT colour, so text on top
       of an accent fill has to be dark. White on --accent-3 is only 3.6:1. */
    --on-accent:     #0f1215;

    /* ── Semantic ── deliberately NOT themed: ok/busy/failed stay
       green/amber/red, in dark-mode tints. Which one needs pushing away from
       the accent moves with the hue: --err-fg was forced orange to separate it
       from the old rose accent and is now free to be a true red, while --ok-fg
       is pulled toward leaf green, away from turquoise. */
    --ok-bg:   #12281a;  --ok-fg:   #62d96f;  --ok-edge:   #204a2b;
    --busy-bg: #2b2410;  --busy-fg: #f0c53f;  --busy-edge: #4c3d14;
    --err-bg:  #2e1616;  --err-fg:  #ff6b6b;  --err-edge:  #55211f;

    /* GRADIENTS: TITLES AND HEADERS ONLY. Pale aqua → deep teal — the mirror
       of the light theme's deep → light, so it still starts at maximum
       contrast and ramps toward the background. */
    --accent-title:  linear-gradient(100deg, var(--accent-1) 0%,
                                     var(--accent-3) 50%, var(--accent-4) 100%);

    /* ── Chart series ── read by ui/analytics.py via css_token(), since Altair
       takes colours as values rather than CSS variables. --accent-3 is too
       light to be a data mark on black (OKLCH L 0.77, above the 0.48–0.67
       band marks need), so series 1 steps down to --accent-4's value. Series
       2 is violet: clear of turquoise for every colour-vision type and of the
       green/amber/red status hues. Validated as a pair against --bg and
       --card (worst CVD ΔE 12.7, normal-vision ΔE 20.3, both ≥ 3:1). A chart
       never needs a third series; if one does, re-run the validator. */
    --series-1:      #14a294;
    --series-2:      #9085e9;
}

/* Gradient TEXT technique, used only by the title/header rules below:
   background + background-clip:text + transparent text-fill. Each use also
   sets a solid `color` first, so a browser without background-clip:text
   renders an accent-coloured heading instead of an invisible one. */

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
/* HEADERS — gradient. Section headings the model emits inside an answer are
   main-page headers, so they take the title ramp like the page title does.
   `width: fit-content` is load-bearing: these are block elements, so without
   it the gradient is computed across the full column width and a short heading
   samples only a thin slice of the ramp, reading as a flat colour. */
[data-testid="stChatMessage"] h1,
[data-testid="stChatMessage"] h2,
[data-testid="stChatMessage"] h3 {
    letter-spacing: -0.015em;
    width: fit-content;
    color: var(--accent-2);
    background: var(--accent-title);
    -webkit-background-clip: text;
    background-clip: text;
    -webkit-text-fill-color: transparent;
}
/* Headings deeper than h3 stay flat — an answer with six heading levels would
   otherwise be all gradient and no hierarchy. */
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

.memex-logo {
    display: flex; align-items: center; justify-content: center;
    gap: 9px; margin-bottom: 0.3rem;
}
/* Sidebar lockup: logo + wordmark on one line, so the logo is sized to the
   wordmark's cap height rather than to a hero scale. */
.memex-logo-icon { font-size: 1.75rem; line-height: 1; }
/* FLAT — the gradient is a main-page device only. The sidebar is chrome: it
   keeps a single flat accent so the page title is the one thing that ramps. */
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
/* The mark sits above the title rather than inline with it: the title is
   gradient TEXT, and a mask-painted span inside that box would take a flat
   currentColor and read as a mismatch beside the ramped letters. */
/* Page header — 72px, close to the README's 96px lockup. */
.memex-mark { font-size: 4.5rem; line-height: 1; margin-bottom: 0.6rem; }
/* TITLE — gradient */
.memex-title {
    font-size: 2.35rem; font-weight: 800; letter-spacing: -0.04em;
    line-height: 1.15;
    /* Shrink the box to the glyphs (and re-centre it) so the ramp spans the
       word. As a full-width block, a centred title samples only the middle of
       the gradient and reads as one flat colour. */
    width: fit-content; margin: 0 auto;
    color: var(--accent-2);
    background: var(--accent-title);
    -webkit-background-clip: text;
    background-clip: text;
    -webkit-text-fill-color: transparent;
}
.memex-subtitle {
    font-size: 0.92rem; color: var(--text-muted); margin-top: 0.5rem;
}
/* HEADER rule — gradient, strongest at the centre, fading to nothing. */
.memex-header::after {
    content: ""; display: block; height: 1px; width: 200px;
    margin: 1.35rem auto 0; border-radius: 1px;
    background: linear-gradient(90deg, transparent, var(--accent-soft),
                                var(--accent-3), var(--accent-soft), transparent);
}

/* ── Empty state ───────────────────────────*/
.memex-empty { text-align: center; padding: 3rem 2rem 1.5rem; }
.memex-empty-icon { font-size: 4rem; line-height: 1; margin-bottom: 1.1rem; }
/* TITLE — gradient */
.memex-empty-title {
    font-size: 1.5rem; font-weight: 700; letter-spacing: -0.025em;
    width: fit-content; margin: 0 auto 0.5rem;   /* see .memex-title */
    color: var(--accent-2);
    background: var(--accent-title);
    -webkit-background-clip: text;
    background-clip: text;
    -webkit-text-fill-color: transparent;
}
.memex-empty-sub {
    font-size: 0.94rem; color: var(--text-muted); line-height: 1.7;
    max-width: 430px; margin: 0 auto;
}
/* Label above the starter-question buttons. */
.memex-empty-label {
    text-align: center; font-size: 0.68rem; color: var(--text-faint);
    text-transform: uppercase; letter-spacing: 0.1em; font-weight: 600;
    margin: 2.25rem 0 0.7rem;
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
/* Page section heading — the sidebar's tick label, at page scale. Flat: it's
   a sub-heading, and the gradient belongs to the page title alone. */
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
/* TITLE — gradient */
.memex-setup-title {
    font-size: 2.6rem; font-weight: 800; letter-spacing: -0.045em;
    width: fit-content; margin: 0 auto 0.6rem;   /* see .memex-title */
    color: var(--accent-2);
    background: var(--accent-title);
    -webkit-background-clip: text;
    background-clip: text;
    -webkit-text-fill-color: transparent;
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
</style>
"""


_ROOT_BLOCK = re.search(r":root\s*\{(.*?)\n\}", MEMEX_CSS, re.DOTALL)


def css_token(name: str) -> str:
    """
    The value of a `--name` token from the :root block above.

    For code that needs a colour as a plain value (Altair chart specs), so the
    :root block stays the only place a colour is written down.
    """
    assert _ROOT_BLOCK is not None, "styles.py: :root block not found"
    match = re.search(rf"--{re.escape(name)}:\s*([^;]+);", _ROOT_BLOCK.group(1))
    if match is None:
        raise KeyError(f"No --{name} token in styles.py :root")
    return match.group(1).strip()


def inject_css():
    """Inject Memex CSS into the Streamlit page."""
    import streamlit as st
    st.markdown(MEMEX_CSS, unsafe_allow_html=True)
