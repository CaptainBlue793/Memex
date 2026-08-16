# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  ingestion/parser.py
#  Routes files to the correct parser and returns clean extracted text.
# ─────────────────────────────────────────

from pathlib import Path

import docx

from utils.logger import get_logger
from utils.file_types import ParserStrategy, get_parser_strategy
from pdfminer.high_level import extract_text
from charset_normalizer import from_path

log = get_logger(__name__)


# ── PDF ────────────────────────────────────

def _parse_pdf(path: Path) -> str:
    """Extract text from a PDF using pdfminer.six."""
    try:
        text = extract_text(str(path))
        if text is None:
            return ""
        else:
            return text
        
    except Exception as e:
        log.error(f"PDF parse failed for {path.name}: {e}")
        return ""


# ── DOCX ───────────────────────────────────

def _parse_docx(path: Path) -> str:
    """Extract text from a .docx file using python-docx."""
    try:
        doc = docx.Document(str(path))
        parts = []

        for p in doc.paragraphs:
            if p.text.strip():
                parts.append(p.text)

        for table in doc.tables:
            for row in table.rows:
                row_cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if row_cells:
                    parts.append(" | ".join(row_cells))

        return "\n".join(parts)

    except Exception as e:
        log.error(f"DOCX parse failed for {path.name}: {e}")
        return ""


# ── Plain text ─────────────────────────────

def _parse_plain_text(path: Path) -> str:
    """
    Read a plain-text file with automatic encoding detection.
    Falls back to UTF-8 with error replacement if detection fails.
    """
    try:
        result = from_path(str(path)).best()
        if result is not None:
            return str(result)
        
        # fallback
        text=path.read_text(encoding="utf-8", errors="replace")
        return text
    
    except Exception as e:
        log.error(f"Plain text parse failed for {path.name}: {e}")
        return ""


# ── Public API ─────────────────────────────

def parse_file(file_path: str | Path) -> str:
    """
    Parse a file and return its full text content.

    Routes to the correct parser based on file extension.
    Returns an empty string if the file is unsupported or parsing fails.

    Args:
        file_path: Absolute or relative path to the file.

    Returns:
        Extracted text as a single string, or "" on failure.

    Example:
        >>> text = parse_file("/home/user/notes/meeting.pdf")
        >>> print(text[:200])
    """
    path = Path(file_path)

    if not path.exists():
        log.warning(f"File not found: {path}")
        return ""

    if not path.is_file():
        log.warning(f"Not a file: {path}")
        return ""

    strategy = get_parser_strategy(path)

    log.debug(f"Parsing {path.name} with strategy={strategy.name}")

    if strategy == ParserStrategy.PDF:
        text = _parse_pdf(path)
    elif strategy == ParserStrategy.DOCX:
        text = _parse_docx(path)
    elif strategy == ParserStrategy.PLAIN_TEXT:
        text = _parse_plain_text(path)
    else:
        log.warning(f"Unsupported file type skipped: {path.name}")
        return ""

    # Normalise whitespace — collapse 3+ blank lines into 2
    import re
    text = re.sub(r"\n{3,}", "\n\n", text).strip()

    char_count = len(text)
    log.debug(f"Parsed {path.name} → {char_count:,} chars")

    return text