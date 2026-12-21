"""The installer's Qt theme pieces: the flat page title, the mode, and the fonts."""
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

REPO = Path(__file__).resolve().parents[2]


def test_page_title_is_flat(qtbot):
    from installer.ui.theme import PageTitle
    title = PageTitle("Welcome to Memex")
    qtbot.addWidget(title)
    assert title.text() == "Welcome to Memex"
    assert title.font().pixelSize() == 18 and title.font().bold()
    assert title.objectName() == "title"


@pytest.mark.parametrize("scheme, system, expected", [
    ("Dark", "light", "dark"), ("Light", "dark", "light"), ("Unknown", "dark", "dark"),
])
def test_window_mode(qtbot, monkeypatch, scheme, system, expected):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication

    from installer.ui import theme
    hints = QGuiApplication.styleHints()
    monkeypatch.setattr(type(hints), "colorScheme", lambda self: getattr(Qt.ColorScheme, scheme))
    monkeypatch.setattr(theme, "system_mode", lambda: system)
    assert theme.window_mode() == expected


def test_fonts_load_or_fall_back(qtbot):
    from installer.ui.theme import load_fonts
    sans, mono = load_fonts(REPO / "ui" / "static" / "fonts")
    assert sans and mono
    assert load_fonts(REPO / "no-such-folder") in (("Segoe UI", "Consolas"), ("Sans Serif", "Monospace"))
