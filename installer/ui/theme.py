"""Qt pieces of the Memex look: the gradient page title and the app's own fonts."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QFont, QFontDatabase, QLinearGradient, QPainter, QPainterPath, QColor
from PySide6.QtWidgets import QLabel

from installer.ui.tokens import TOKENS, stylesheet  # noqa: F401  (re-exported)

FALLBACK_FONTS = ("Segoe UI", "Consolas") if sys.platform == "win32" else ("Sans Serif", "Monospace")


class GradientTitle(QLabel):
    """A page title in Memex's turquoise gradient (accent-1 → accent-3 → accent-4)."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        font = QFont(self.font())
        font.setPixelSize(18)
        font.setBold(True)
        self.setFont(font)
        self.setObjectName("title")

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        metrics = self.fontMetrics()
        width = max(metrics.horizontalAdvance(self.text()), 1)
        gradient = QLinearGradient(QPointF(0, 0), QPointF(width, 0))
        gradient.setColorAt(0.0, QColor(TOKENS["accent-1"]))
        gradient.setColorAt(0.5, QColor(TOKENS["accent-3"]))
        gradient.setColorAt(1.0, QColor(TOKENS["accent-4"]))
        path = QPainterPath()
        path.addText(QPointF(0, metrics.ascent() + (self.height() - metrics.height()) / 2),
                     self.font(), self.text())
        painter.fillPath(path, gradient)
        painter.end()


def load_fonts(font_dir: Path | None) -> tuple[str, str]:
    """Load Inter and Fira Code from Memex's own font files; fall back to the system's."""
    sans, mono = FALLBACK_FONTS
    if font_dir and Path(font_dir).is_dir():
        for path in sorted(Path(font_dir).glob("*.woff2")) + sorted(Path(font_dir).glob("*.ttf")):
            font_id = QFontDatabase.addApplicationFont(str(path))
            if font_id < 0:
                continue
            families = QFontDatabase.applicationFontFamilies(font_id)
            if not families:
                continue
            if "fira" in path.name.lower() or "mono" in path.name.lower():
                mono = families[0]
            else:
                sans = families[0]
    return sans, mono
