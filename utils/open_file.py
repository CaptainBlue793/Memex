# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  utils/open_file.py
#  Opens a source file on this computer, in the program the user normally uses.
# ─────────────────────────────────────────

import os
import subprocess
import sys
from pathlib import Path

# Types that open in a viewer or editor. Everything else is only shown in its
# folder, because "open" can mean "run": Windows hands a .py file to Python and
# a .js file to its script host, and an .xlsm can hold macros. Add a type here only if opening it is harmless.
OPENABLE = frozenset({
    ".pdf", ".docx", ".pptx", ".xlsx", ".txt", ".md", ".csv", ".html",
    ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp",
})


def open_file(path: str) -> bool:
    """
    Open a document or a folder, or show any other file in its folder.

    Returns True if it was opened, False if it was shown in its folder.
    Raises FileNotFoundError if it's gone, or OSError if nothing can open it.
    """
    target = Path(path)
    if target.is_dir():
        _launch(target)                 # a project's folder: opens in the file manager
        return True
    if not target.is_file():
        raise FileNotFoundError(path)
    if target.suffix.lower() in OPENABLE:
        _launch(target)
        return True
    _reveal(target)
    return False


def _launch(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(path)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


def _reveal(path: Path) -> None:
    if sys.platform == "win32":
        # One string, not a list: Explorer wants the quotes around the path only,
        # and a Windows path can't contain a quote itself.
        explorer = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "explorer.exe"
        subprocess.Popen(f'"{explorer}" /select,"{path}"')
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path.parent)])
