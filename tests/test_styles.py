# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_styles.py
#  The app's CSS is built from utils/palette.py: no colour is
#  written anywhere else, and every variable a rule reads exists.
# ─────────────────────────────────────────

import re
import tomllib
from pathlib import Path

import pytest

from ui.styles import LAYOUT_TOKENS, MEMEX_CSS, root_css
from utils.palette import MODES, palette, streamlit_theme

REPO = Path(__file__).resolve().parents[1]
COLOUR = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b|rgba?\(|hsla?\(")


def test_no_colour_literals_in_the_rules():
    assert not COLOUR.findall(MEMEX_CSS)
    assert ":root" not in MEMEX_CSS
    assert "accent-title" not in MEMEX_CSS
    assert "background-clip" not in MEMEX_CSS


@pytest.mark.parametrize("mode", MODES)
def test_every_variable_exists(mode):
    known = set(palette(mode)) | set(LAYOUT_TOKENS)
    used = set(re.findall(r"var\(--([\w-]+)", MEMEX_CSS))
    assert used, "the rules should read the palette"
    assert used <= known, used - known


def test_root_css_carries_every_token():
    css = root_css("dark")
    assert css.startswith(":root {")
    assert "--bg: #0B1220;" in css and "--radius: 12px;" in css
    for name in palette("dark"):
        assert f"--{name}: " in css, name


def test_config_toml_matches_the_light_theme():
    config = tomllib.loads((REPO / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert config["theme"] == streamlit_theme("light")


def test_no_colour_literals_in_ui_modules():
    for path in sorted((REPO / "ui").glob("*.py")):
        if path.name == "styles.py":          # its rules are MEMEX_CSS, checked above
            continue
        assert not COLOUR.findall(path.read_text(encoding="utf-8")), path.name


def test_the_logo_image_is_sized_by_one_rule():
    """The logo is 1em of whatever holds it; a second rule for its class would resize it."""
    from ui.components import LOGO_IMG
    name = re.search(r'class="([\w-]+)"', LOGO_IMG).group(1)
    assert len(re.findall(rf"\.{name}\b(?!-)", MEMEX_CSS)) == 1


def test_the_left_panel_takes_forty_percent():
    """40/60: all three widths, since Streamlit sets the sidebar's own inline."""
    rule = re.search(r'stSidebar"\]\[aria-expanded="true"\] \{\s*(width:[^}]+)\}', MEMEX_CSS).group(1)
    assert re.findall(r"([\w-]+): max\(40vw, \d+px\) !important", rule) == [
        "width", "min-width", "max-width"]
