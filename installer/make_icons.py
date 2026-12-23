"""Draw the logo's PNG and ICO files from images/logo.svg and images/logo-small.svg.

Run it after changing either drawing, and commit what it writes:

    uv run --group installer python -m installer.make_icons

logo-small.svg is the same mark with one ring: at 16 and 24 pixels two rings blur together.
"""
from __future__ import annotations

import io
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

REPO = Path(__file__).resolve().parent.parent
LOGO = REPO / "images" / "logo.svg"
SMALL = REPO / "images" / "logo-small.svg"
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)
SMALL_UP_TO = 24


def draw(svg: Path, size: int) -> Image.Image:
    image = QImage(size * 4, size * 4, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(str(svg)).render(painter)
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    big = Image.open(io.BytesIO(bytes(buffer.data()))).convert("RGBA")
    return big.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    draw(LOGO, 512).save(REPO / "images" / "logo.png", optimize=True)
    assets = REPO / "installer" / "assets"
    draw(LOGO, 256).save(assets / "memex.png", optimize=True)
    icons = [draw(SMALL if s <= SMALL_UP_TO else LOGO, s) for s in ICO_SIZES]
    icons[-1].save(assets / "memex.ico", sizes=[(s, s) for s in ICO_SIZES], append_images=icons[:-1])


if __name__ == "__main__":
    main()
