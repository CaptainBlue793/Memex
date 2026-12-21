"""Qt pieces of the Memex look: the page title, the light/dark mode, and the app's own fonts."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
from PySide6.QtWidgets import QLabel

from installer.ui.tokens import stylesheet, tick_icon  # noqa: F401  (re-exported)
from utils.appearance import system_mode

FALLBACK_FONTS = ("Segoe UI", "Consolas") if sys.platform == "win32" else ("Sans Serif", "Monospace")


class PageTitle(QLabel):
    """A page title: bold, flat, in the heading colour (set by the stylesheet's #title)."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        font = QFont(self.font())
        font.setPixelSize(18)
        font.setBold(True)
        self.setFont(font)
        self.setObjectName("title")


def window_mode() -> str:
    """Light or dark, as the desktop says; Qt's answer first, then Memex's own check."""
    scheme = QGuiApplication.styleHints().colorScheme()
    if scheme == Qt.ColorScheme.Dark:
        return "dark"
    if scheme == Qt.ColorScheme.Light:
        return "light"
    return system_mode()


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
