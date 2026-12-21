"""Build MemexSetup.exe.

    uv run --only-group release python -m installer.build --dev      (see docs/releasing.md)
"""
from __future__ import annotations

import shutil
from pathlib import Path


def convert_fonts(src: Path, out: Path) -> list[Path]:
    """TTF copies of the app's .woff2 fonts (Qt can't read woff2 here), with their licences."""
    from fontTools.ttLib import TTFont

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    made = []
    for path in sorted(Path(src).glob("*.woff2")):
        font = TTFont(str(path))
        font.flavor = None
        target = out / (path.stem + ".ttf")
        font.save(str(target))
        made.append(target)
    for licence in Path(src).glob("*-LICENSE.txt"):
        shutil.copy2(licence, out / licence.name)
    return made
