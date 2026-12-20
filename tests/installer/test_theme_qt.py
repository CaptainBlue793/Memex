"""The installer's Qt theme pieces: the gradient title and the fonts."""
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from installer.ui.tokens import TOKENS  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


def test_gradient_title_paints(qtbot):
    from PySide6.QtGui import QColor, QImage

    from installer.ui.theme import GradientTitle
    title = GradientTitle("Welcome to Memex")
    qtbot.addWidget(title)
    title.resize(title.sizeHint())
    image = QImage(title.size(), QImage.Format.Format_ARGB32)
    image.fill(QColor(TOKENS["bg"]))
    title.render(image)
    bg = QColor(TOKENS["bg"]).rgb()
    seen = {image.pixel(x, y) for x in range(image.width()) for y in range(image.height())} - {bg}
    assert len(seen) >= 2
    assert title.font().pixelSize() == 18 and title.font().bold()


def test_fonts_load_or_fall_back(qtbot):
    from installer.ui.theme import load_fonts
    sans, mono = load_fonts(REPO / "ui" / "static" / "fonts")
    assert sans and mono
    assert load_fonts(REPO / "no-such-folder") in (("Segoe UI", "Consolas"), ("Sans Serif", "Monospace"))
