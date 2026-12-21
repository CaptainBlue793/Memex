"""installer/build.py: what goes into MemexSetup.exe."""
from pathlib import Path

import pytest

from installer import build

REPO = Path(__file__).resolve().parents[2]
APP_FONTS = REPO / "ui" / "static" / "fonts"


def test_convert_fonts_makes_loadable_ttf(tmp_path, qtbot):
    pytest.importorskip("fontTools")
    pytest.importorskip("brotli")
    made = build.convert_fonts(APP_FONTS, tmp_path)
    assert sorted(p.name for p in made) == ["FiraCode-Regular.ttf", "InterVariable.ttf"]
    assert (tmp_path / "Inter-LICENSE.txt").is_file()
    assert (tmp_path / "FiraCode-LICENSE.txt").is_file()
    assert not list(tmp_path.glob("*.woff2"))

    from installer.ui.theme import load_fonts
    sans, mono = load_fonts(tmp_path)
    assert "Inter" in sans
    assert "Fira Code" in mono
