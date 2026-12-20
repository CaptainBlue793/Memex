"""The installer wears Memex's own colours."""
import re
from pathlib import Path

from installer.ui.tokens import TOKENS, stylesheet

REPO = Path(__file__).resolve().parents[2]


def _app_tokens():
    css = (REPO / "ui" / "styles.py").read_text(encoding="utf-8")
    root = re.search(r":root\s*\{(.*?)\n\}", css, re.DOTALL).group(1)   # as styles.py finds it
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})\s*;", root))


def test_tokens_match_the_app():
    app = _app_tokens()
    assert len(TOKENS) >= 26
    for name, value in TOKENS.items():
        assert app.get(name, "").lower() == value.lower(), name


def test_stylesheet_uses_only_tokens():
    colours = set(re.findall(r"#[0-9a-fA-F]{6}\b", stylesheet()))
    assert colours, "the stylesheet should use the theme"
    assert colours <= {v.lower() for v in TOKENS.values()} | set(TOKENS.values())


def test_stylesheet_styles_the_named_widgets():
    qss = stylesheet()
    for selector in ("#rail", '#step[state="on"]', '#step[state="done"]', "QPushButton#primary",
                     "QProgressBar::chunk", '#pill[status="ok"]', '#pill[status="warn"]',
                     '#pill[status="block"]', '#card[selected="true"]', "QLineEdit",
                     "QCheckBox::indicator:checked"):
        assert selector in qss, selector


def test_ticked_boxes_show_a_check_mark():
    qss = stylesheet(check_icon="C:/x/check.svg")
    assert "image: url(C:/x/check.svg)" in qss
    svg = (REPO / "installer" / "assets" / "check.svg").read_text(encoding="utf-8")
    assert TOKENS["on-accent"] in svg
