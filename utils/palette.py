# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  utils/palette.py
#  The Nordic palette: every colour Memex shows, in a light
#  mode and its dark twin. The one place a colour is written down.
#
#  Generated from it:
#    • the app's CSS :root variables   (ui/styles.py: root_css)
#    • Streamlit's own theme options   (streamlit_theme / streamlit_flags)
#    • the installer's Qt stylesheet   (installer/ui/tokens.py: stylesheet)
#
#  Tokens are named for their ROLE, never their value (--accent-3, not
#  --blue), so a re-theme is a value swap. Both modes carry exactly the same
#  names; tests/test_palette.py fails if they drift, and checks contrast.
#
#  Standard library only: the installer imports this, and it must not pull in
#  Streamlit or anything heavy.
# ─────────────────────────────────────────

from __future__ import annotations

MODES = ("light", "dark")

LIGHT: dict[str, str] = {
    # ── Surfaces ── cool near-white ground; the sidebar a step darker,
    #    cards pure white so they lift off the ground.
    "bg":            "#F8FAFC",
    "panel":         "#EEF2F6",   # sidebar, widget surfaces
    "card":          "#FFFFFF",   # raised: cards, inputs, chips
    "track":         "#E2E8F0",   # empty meter / slider troughs
    "border":        "#DCE3EA",   # hairline
    "border-strong": "#C3CDD8",

    # On a light ground depth is a soft slate wash under a white card.
    "shadow-sm":     "0 1px 2px rgba(15, 23, 42, 0.06)",
    "shadow-md":     "0 2px 8px rgba(15, 23, 42, 0.08)",
    "shadow-lg":     "0 12px 32px rgba(15, 23, 42, 0.12)",

    # ── Ink ── slate, darkest first. Every step clears AA (4.5:1) on bg,
    #    panel and card, so any of them is safe for small text.
    "heading":       "#0F172A",
    "text":          "#1E293B",
    "text-dim":      "#334155",
    "text-muted":    "#5B6779",
    "text-faint":    "#5F6B7D",

    # ── Accent ── one calm blue. ROLE ORDER: accent-1 carries the most
    #    contrast against bg, accent-4 the least — on a light ground that
    #    makes accent-1 the darkest. accent-3 is THE accent: text, icons,
    #    button fills.
    "accent-1":      "#1E3A8A",
    "accent-2":      "#2A4DB8",
    "accent-3":      "#2F5BD3",
    "accent-4":      "#5B7FE0",   # decorative fills (meters, bars)
    "accent-soft":   "rgba(47, 91, 211, 0.35)",   # borders
    "accent-faint":  "rgba(47, 91, 211, 0.08)",   # hovers
    "accent-tint":   "#E8EEFC",                   # solid tinted fill
    "accent-edge":   "#C7D5F7",                   # border for a tinted fill
    "accent-glow":   "rgba(47, 91, 211, 0.22)",   # focus rings
    "on-accent":     "#FFFFFF",                   # text on an accent fill

    # ── Status ── green / amber / red, never themed: deep inks on pale tints.
    "ok-bg":   "#EEF8F2", "ok-fg":   "#2C7A4C", "ok-edge":   "#B9DEC8",
    "busy-bg": "#FDF3DC", "busy-fg": "#8A5A00", "busy-edge": "#F0D9A0",
    "err-bg":  "#FDECEC", "err-fg":  "#B42318", "err-edge":  "#F5C2BE",

    # ── Chart series ── read by ui/analytics.py through css_token. Blue for
    #    the accent family, raspberry for the second: clear of blue for every
    #    colour-vision type and of the amber/red status hues. Validated as a
    #    pair on bg and card with the dataviz palette validator: worst CVD
    #    ΔE 16.8 (protan), normal vision ΔE 25.8, both ≥ 3:1.
    "series-1":      "#2F5BD3",
    "series-2":      "#B5446E",
}

DARK: dict[str, str] = {
    # ── Surfaces ── deep navy, each raised surface LIGHTER than what it
    #    sits on: bg < panel < card.
    "bg":            "#0B1220",
    "panel":         "#111A2B",
    "card":          "#172235",
    "track":         "#1E2A3F",
    "border":        "#24324A",
    "border-strong": "#34465F",

    # On a dark ground the lighter card does the elevation; these just seat it.
    "shadow-sm":     "0 1px 2px rgba(0, 0, 0, 0.30)",
    "shadow-md":     "0 2px 10px rgba(0, 0, 0, 0.40)",
    "shadow-lg":     "0 10px 32px rgba(0, 0, 0, 0.50)",

    # ── Ink ── near-white down to slate grey; each clears AA on every surface.
    "heading":       "#F1F5F9",
    "text":          "#E2E8F0",
    "text-dim":      "#CBD5E1",
    "text-muted":    "#94A3B8",
    "text-faint":    "#8C9BB1",

    # ── Accent ── the same blue, lifted to read on navy. ROLE ORDER as in
    #    light: accent-1 the most contrast against bg — here the lightest.
    "accent-1":      "#C7D7FF",
    "accent-2":      "#A3BDFF",
    "accent-3":      "#7AA2FF",
    "accent-4":      "#5B84F0",
    "accent-soft":   "rgba(122, 162, 255, 0.38)",
    "accent-faint":  "rgba(122, 162, 255, 0.10)",
    "accent-tint":   "#1A2A4A",
    "accent-edge":   "#2C4374",
    "accent-glow":   "rgba(122, 162, 255, 0.25)",
    "on-accent":     "#0B1220",   # the accent is light, so text on it is dark

    # ── Status ── bright inks on deep tints.
    "ok-bg":   "#12291E", "ok-fg":   "#6FCF97", "ok-edge":   "#1F4A33",
    "busy-bg": "#2B2410", "busy-fg": "#F0C53F", "busy-edge": "#4C3D14",
    "err-bg":  "#2E1616", "err-fg":  "#FF7B72", "err-edge":  "#55211F",

    # ── Chart series ── series-1 steps down from accent-3 (too light to be a
    #    data mark on navy). Validated on bg and card: worst CVD ΔE 13.4
    #    (protan), normal vision ΔE 22.6, both ≥ 3:1.
    "series-1":      "#5B8DEF",
    "series-2":      "#D9609A",
}

_BY_MODE = {"light": LIGHT, "dark": DARK}


def palette(mode: str) -> dict[str, str]:
    """A copy of the tokens for `mode` ("light" or "dark")."""
    if mode not in _BY_MODE:
        raise ValueError(f"Unknown mode {mode!r}: expected one of {MODES}")
    return dict(_BY_MODE[mode])


def streamlit_theme(mode: str) -> dict[str, str]:
    """Streamlit's own theme options for `mode`, so its widgets match Memex's components."""
    p = palette(mode)
    return {
        "base": mode,
        "primaryColor": p["accent-3"],
        "backgroundColor": p["bg"],
        "secondaryBackgroundColor": p["panel"],
        "textColor": p["text"],
    }


def streamlit_flags(mode: str) -> list[str]:
    """`streamlit run` flags that start the app in `mode` from its first paint."""
    flags: list[str] = []
    for name, value in streamlit_theme(mode).items():
        flags += [f"--theme.{name}", value]
    return flags
