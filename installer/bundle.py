"""Files carried inside the frozen MemexSetup.exe (PyInstaller unpacks them to sys._MEIPASS).

The build (installer/build.py) puts each file at exactly these names. Assets and fonts keep
their source-relative paths, so the modules that find them via __file__ need no change.
"""
from __future__ import annotations

import sys
from pathlib import Path

BUNDLED_UV = "uv.exe"
BUNDLED_PAYLOAD = "memex-src.zip"
BUNDLED_ASSETS = "installer/assets"
BUNDLED_FONTS = "ui/static/fonts"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundled(name: str) -> Path | None:
    """The bundled file or folder `name`, or None when running from source or it isn't there."""
    base = getattr(sys, "_MEIPASS", None)
    if not is_frozen() or not base:
        return None
    path = Path(base) / name
    return path if path.exists() else None
