# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  ingestion/parser.py
#  Routes files to the correct parser and returns clean extracted text.
# ─────────────────────────────────────────

import re
from contextlib import closing
from pathlib import Path

import docx
import pypdfium2 as pdfium

from ingestion import ocr
from utils.logger import get_logger
from utils.file_types import ParserStrategy, get_parser_strategy
from pdfminer.high_level import extract_text
from charset_normalizer import from_path

log = get_logger(__name__)


# ── PDF ────────────────────────────────────

def _parse_pdf(path: Path) -> str:
    """
    Extract text from a PDF, falling back to OCR for scanned pages.

    pdfminer reads the text layer and keeps the best layout. A scanned PDF has
    no text layer, so pdfminer returns next to nothing; when the document
    averages fewer than `min_page_chars` per page it is treated as scanned and
    re-read page by page.
    """
    try:
        text = extract_text(str(path)) or ""
    except Exception as e:
        log.error(f"PDF parse failed for {path.name}: {e}")
        text = ""

    settings = ocr.get_settings()
    if not (settings.scanned_pdfs and ocr.is_available()):
        return text

    try:
        # pdfium documents hold a native file handle; close it deterministically.
        with closing(pdfium.PdfDocument(str(path))) as pdf:
            if len(text.strip()) >= settings.min_page_chars * len(pdf):
                return text
            log.info(f"Little or no text layer — OCR-ing {path.name} ({len(pdf)} pages)")
            return _ocr_pdf_pages(pdf, path, settings)
    except Exception as e:
        log.error(f"PDF OCR failed for {path.name}: {e}")
        return text


def _ocr_pdf_pages(pdf: pdfium.PdfDocument, path: Path, settings: ocr.OCRSettings) -> str:
    """
    Read each page from its own text layer when it has one, OCR otherwise.

    Deciding per page handles mixed documents — a typed report with scanned
    signature pages appended — without OCR-ing pages that already have text.
    """
    page_count = len(pdf)
    if page_count > settings.max_pdf_pages:
        log.warning(
            f"{path.name}: OCR limited to the first {settings.max_pdf_pages} "
            f"of {page_count} pages"
        )

    pages = []
    for i in range(min(page_count, settings.max_pdf_pages)):
        page = pdf[i]
        try:
            layer = page.get_textpage().get_text_range()
            if len(layer.strip()) >= settings.min_page_chars:
                pages.append(layer)
                continue
            bitmap = page.render(scale=settings.render_dpi / 72)
            pages.append(ocr.ocr_image(bitmap.to_pil()))
        finally:
            page.close()

    return "\n\n".join(p.strip() for p in pages if p.strip())


# ── Image (OCR) ────────────────────────────

def _parse_image(path: Path) -> str:
    """Extract text from a photo, screenshot or scan with OCR."""
    return ocr.ocr_image_file(path)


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
    elif strategy == ParserStrategy.IMAGE:
        text = _parse_image(path)
    else:
        log.warning(f"Unsupported file type skipped: {path.name}")
        return ""

    # Normalise whitespace — collapse 3+ blank lines into 2
    text = re.sub(r"\n{3,}", "\n\n", text).strip()

    char_count = len(text)
    log.debug(f"Parsed {path.name} → {char_count:,} chars")

    return text