"""The installer wears Memex's own colours, from utils/palette.py, in light or dark."""
import re
from pathlib import Path

import pytest

from installer.ui.tokens import stylesheet, tick_icon, tick_svg
from utils.palette import MODES, palette

REPO = Path(__file__).resolve().parents[2]
COLOUR = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b|rgba?\(|hsla?\(")


@pytest.mark.parametrize("mode", MODES)
def test_stylesheet_uses_only_the_palette(mode):
    colours = {c.upper() for c in re.findall(r"#[0-9a-fA-F]{6}\b", stylesheet(mode))}
    assert colours, "the stylesheet should use the theme"
    assert colours <= {v.upper() for v in palette(mode).values()}
    assert "#title" in stylesheet(mode)


@pytest.mark.parametrize("mode", MODES)
def test_stylesheet_styles_the_named_widgets(mode):
    qss = stylesheet(mode)
    for selector in ("#rail", '#step[state="on"]', '#step[state="done"]', "QPushButton#primary",
                     "QProgressBar::chunk", '#pill[status="ok"]', '#pill[status="warn"]',
                     '#pill[status="block"]', '#card[selected="true"]', "QLineEdit",
                     "QCheckBox::indicator:checked"):
        assert selector in qss, selector


@pytest.mark.parametrize("mode", MODES)
def test_tick_matches_the_accent_text(mode):
    assert palette(mode)["on-accent"] in tick_svg(mode)
    assert tick_icon(mode).read_text(encoding="utf-8") == tick_svg(mode)
    qss = stylesheet(mode, check_icon="C:/x/t.svg")
    assert "image: url(C:/x/t.svg)" in qss


def test_installer_modules_have_no_colour_literals():
    for path in sorted((REPO / "installer" / "ui").glob("*.py")):
        assert not COLOUR.findall(path.read_text(encoding="utf-8")), path.name
    assert not (REPO / "installer" / "assets" / "check.svg").exists()
