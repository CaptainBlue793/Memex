# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  utils/file_types.py
#  Maps file extensions to parser strategies. Used by ingestion/parser.py to route files.
# ─────────────────────────────────────────

from enum import Enum, auto
from pathlib import Path


class ParserStrategy(Enum):
    PDF = auto()
    DOCX = auto()
    PPTX = auto()         # PowerPoint
    XLSX = auto()         # Excel
    NOTEBOOK = auto()     # Jupyter
    PLAIN_TEXT = auto()   # .txt, .md, .py, .html, .json, .csv ....
    IMAGE = auto()        # photos, screenshots, scans — read with OCR
    UNSUPPORTED = auto()


# Extension → strategy mapping
EXTENSION_MAP: dict[str, ParserStrategy] = {
    # PDF
    ".pdf": ParserStrategy.PDF,

    # Word documents
    ".docx": ParserStrategy.DOCX,
    # NOTE: legacy binary ".doc" is intentionally unsupported — python-docx
    # can only read the modern XML ".docx" format, so ".doc" would always fail.
    # The same goes for ".xls" and ".ppt".

    # Slides, spreadsheets and notebooks
    ".pptx":  ParserStrategy.PPTX,
    ".xlsx":  ParserStrategy.XLSX,
    ".xlsm":  ParserStrategy.XLSX,
    ".ipynb": ParserStrategy.NOTEBOOK,

    # Plain text family
    ".txt":  ParserStrategy.PLAIN_TEXT,
    ".md":   ParserStrategy.PLAIN_TEXT,
    ".rst":  ParserStrategy.PLAIN_TEXT,

    # Code files (treated as plain text)
    ".py":   ParserStrategy.PLAIN_TEXT,
    ".js":   ParserStrategy.PLAIN_TEXT,
    ".ts":   ParserStrategy.PLAIN_TEXT,
    ".jsx":  ParserStrategy.PLAIN_TEXT,
    ".tsx":  ParserStrategy.PLAIN_TEXT,
    ".java": ParserStrategy.PLAIN_TEXT,
    ".c":    ParserStrategy.PLAIN_TEXT,
    ".cpp":  ParserStrategy.PLAIN_TEXT,
    ".go":   ParserStrategy.PLAIN_TEXT,
    ".rs":   ParserStrategy.PLAIN_TEXT,
    ".rb":   ParserStrategy.PLAIN_TEXT,
    ".sh":   ParserStrategy.PLAIN_TEXT,
    ".yaml": ParserStrategy.PLAIN_TEXT,
    ".yml":  ParserStrategy.PLAIN_TEXT,
    ".toml": ParserStrategy.PLAIN_TEXT,
    # NOTE: ".env" is intentionally NOT indexed — these files routinely hold
    # API keys/secrets that must never be embedded into the vector store.

    # Data / markup
    ".csv":  ParserStrategy.PLAIN_TEXT,
    ".json": ParserStrategy.PLAIN_TEXT,
    ".html": ParserStrategy.PLAIN_TEXT,
    ".xml":  ParserStrategy.PLAIN_TEXT,

    # Images (OCR). GIF is left out: it's almost always an animation or a
    # small web graphic, and rarely holds text worth indexing.
    ".png":  ParserStrategy.IMAGE,
    ".jpg":  ParserStrategy.IMAGE,
    ".jpeg": ParserStrategy.IMAGE,
    ".tif":  ParserStrategy.IMAGE,
    ".tiff": ParserStrategy.IMAGE,
    ".bmp":  ParserStrategy.IMAGE,
    ".webp": ParserStrategy.IMAGE,
}


def _images_enabled() -> bool:
    """
    Images count as supported only while OCR can actually read them.

    Without this gate an install lacking the OCR engine (or with `ocr.images`
    switched off) would still walk, hash and record every image in the profile
    as "no text" — work that produces nothing searchable.
    """
    # Imported lazily: ingestion sits above utils, and this is the one place
    # file typing depends on runtime configuration.
    from ingestion import ocr
    return ocr.get_settings().images and ocr.is_available()


def get_parser_strategy(file_path: str | Path) -> ParserStrategy:
    """
    Return the ParserStrategy for a given file path based on its extension.

    Args:
        file_path: Path to the file (string or Path object).

    Returns:
        ParserStrategy enum value. If the extension is not recognized, returns ParserStrategy.UNSUPPORTED.

    Example:
        >>> get_parser_strategy("notes/meeting.pdf")
        <ParserStrategy.PDF: 1>
        >>> get_parser_strategy("src/main.py")
        <ParserStrategy.PLAIN_TEXT: 3>
    """
    path = Path(file_path)
    if path.name.startswith("~$"):
        # Office's marker that a document is open. Named like it, but holds no content.
        return ParserStrategy.UNSUPPORTED
    ext = path.suffix.lower()
    return EXTENSION_MAP.get(ext, ParserStrategy.UNSUPPORTED)


def is_supported(file_path: str | Path) -> bool:
    """
    Return True if Memex knows how to parse this file type.

    Example:
        >>> is_supported("report.pdf")
        True
        >>> is_supported("archive.zip")
        False
    """
    strategy = get_parser_strategy(file_path)
    if strategy == ParserStrategy.IMAGE:
        return _images_enabled()
    return strategy != ParserStrategy.UNSUPPORTED


def supported_extensions() -> list[str]:
    """Return a sorted list of every extension Memex will currently index."""
    # A bare ".png" parses as a dotfile with no suffix, so give it a stem.
    return sorted(ext for ext in EXTENSION_MAP if is_supported(f"file{ext}"))