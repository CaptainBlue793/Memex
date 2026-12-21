# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_palette.py
#  The Nordic light and dark palette: both modes complete,
#  the values the design pins, and contrast that reads.
# ─────────────────────────────────────────

import ast
import sys
from pathlib import Path

import pytest

from utils import palette as pal
from utils.palette import DARK, LIGHT, MODES, palette, streamlit_flags, streamlit_theme

MODULE = Path(pal.__file__)


def _luminance(hex_colour: str) -> float:
    h = hex_colour.lstrip("#")
    channels = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    """WCAG 2.x contrast ratio of two #RRGGBB colours."""
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_both_modes_have_the_same_tokens():
    assert LIGHT.keys() == DARK.keys()
    assert "accent-title" not in LIGHT
    assert MODES == ("light", "dark")


PINNED = {
    "bg": ("#F8FAFC", "#0B1220"),
    "panel": ("#EEF2F6", "#111A2B"),
    "card": ("#FFFFFF", "#172235"),
    "border": ("#DCE3EA", "#24324A"),
    "heading": ("#0F172A", "#F1F5F9"),
    "text": ("#1E293B", "#E2E8F0"),
    "text-muted": ("#5B6779", "#94A3B8"),
    "accent-3": ("#2F5BD3", "#7AA2FF"),
    "accent-tint": ("#E8EEFC", "#1A2A4A"),
    "on-accent": ("#FFFFFF", "#0B1220"),
    "ok-fg": ("#2C7A4C", "#6FCF97"),   # design table #2E7D4F, nudged to clear 4.5:1 on panel
}


@pytest.mark.parametrize("token", PINNED)
def test_pinned_values(token):
    light, dark = PINNED[token]
    assert LIGHT[token].upper() == light and DARK[token].upper() == dark


@pytest.mark.parametrize("mode", MODES)
def test_text_reads_on_every_surface(mode):
    p = palette(mode)
    for ink in ("heading", "text", "text-dim", "text-muted", "text-faint", "accent-3"):
        for surface in ("bg", "panel", "card"):
            assert contrast(p[ink], p[surface]) >= 4.5, (mode, ink, surface)


@pytest.mark.parametrize("mode", MODES)
def test_accent_pairs_read(mode):
    p = palette(mode)
    for ink, ground in (("on-accent", "accent-3"), ("accent-3", "accent-tint"),
                        ("ok-fg", "ok-bg"), ("busy-fg", "busy-bg"), ("err-fg", "err-bg"),
                        ("ok-fg", "panel")):
        assert contrast(p[ink], p[ground]) >= 4.5, (mode, ink, ground)


@pytest.mark.parametrize("mode", MODES)
def test_chart_marks_stand_out(mode):
    p = palette(mode)
    for series in ("series-1", "series-2"):
        for surface in ("bg", "card"):
            assert contrast(p[series], p[surface]) >= 3.0, (mode, series, surface)


@pytest.mark.parametrize("mode", MODES)
def test_accent_ordering(mode):
    p = palette(mode)
    ratios = [contrast(p[f"accent-{i}"], p["bg"]) for i in (1, 2, 3, 4)]
    assert ratios == sorted(ratios, reverse=True), (mode, ratios)


def test_streamlit_theme_and_flags():
    dark = streamlit_theme("dark")
    assert list(dark) == ["base", "primaryColor", "backgroundColor",
                          "secondaryBackgroundColor", "textColor"]
    assert dark["base"] == "dark" and dark["backgroundColor"].upper() == "#0B1220"
    assert streamlit_theme("light")["primaryColor"].upper() == "#2F5BD3"
    flags = streamlit_flags("light")
    assert flags[:2] == ["--theme.base", "light"]
    assert flags[2:4] == ["--theme.primaryColor", LIGHT["accent-3"]]
    assert len(flags) == 10


def test_palette_returns_a_copy_and_rejects_other_modes():
    p = palette("light")
    p["bg"] = "#000000"
    assert LIGHT["bg"] != "#000000"
    with pytest.raises(ValueError):
        palette("blue")


def test_standard_library_only():
    tree = ast.parse(MODULE.read_text(encoding="utf-8"))
    names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module.split(".")[0] for n in ast.walk(tree)
              if isinstance(n, ast.ImportFrom) and n.module and n.level == 0}
    assert names <= set(sys.stdlib_module_names) | {"__future__"}, names
