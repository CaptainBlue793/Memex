# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  ingestion/parser.py
#  Routes files to the correct parser and returns clean extracted text.
# ─────────────────────────────────────────

import io
import json
import re
import zipfile
from bisect import bisect_right
from collections.abc import Iterator
from contextlib import closing
from datetime import datetime
from itertools import accumulate
from pathlib import Path

import docx
import openpyxl
import pptx
import pypdfium2 as pdfium
from lxml import etree

from ingestion import ocr
from utils.logger import get_logger
from utils.file_types import ParserStrategy, get_parser_strategy
from pdfminer.high_level import extract_text
from charset_normalizer import from_path
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER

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


# ── Office files in general ────────────────

# PowerPoint and Excel files are zip archives. A small one can unpack to
# something that fills the memory, by accident or by design.
_MAX_UNPACKED_BYTES = 500 * 1024 * 1024


def _check_unpacked_size(path: Path) -> None:
    with zipfile.ZipFile(path) as archive:
        size = sum(part.file_size for part in archive.infolist())
    if size > _MAX_UNPACKED_BYTES:
        raise ValueError(f"too large to read: {size // 2**20:,} MB unpacked")


# ── PowerPoint ─────────────────────────────

# The same on every slide, so they'd only be noise.
_SLIDE_FURNITURE = {PP_PLACEHOLDER.SLIDE_NUMBER, PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.DATE}


_DRAWING = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _parse_pptx(path: Path) -> str:
    """Text of each slide, numbered: its title, text, tables and speaker notes."""
    try:
        _check_unpacked_size(path)
        slides = []
        for number, slide in enumerate(pptx.Presentation(str(path)).slides, start=1):
            title_shape = slide.shapes.title
            # The title's place can hold a picture, which has no text.
            title_frame = getattr(title_shape, "text_frame", None)
            title = " ".join(title_frame.text.split()) if title_frame is not None else ""
            lines: list[str] = []
            for shape in slide.shapes:
                if title_shape is not None and shape.shape_id == title_shape.shape_id:
                    continue
                try:
                    lines.extend(_shape_lines(shape))
                except Exception as e:
                    # One odd shape shouldn't cost the whole presentation.
                    log.warning(f"{path.name}: skipped a shape on slide {number}: {e}")
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
                notes = _lines(slide.notes_slide.notes_text_frame.text)
                if notes:
                    lines.append("Notes: " + "\n".join(notes))
            if title or lines:
                heading = f"Slide {number}: {title}" if title else f"Slide {number}"
                slides.append("\n".join([heading, *lines]))
        return "\n\n".join(slides)

    except Exception as e:
        log.error(f"PPTX parse failed for {path.name}: {e}")
        return ""


def _shape_lines(shape) -> Iterator[str]:
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        for inner in shape.shapes:
            yield from _shape_lines(inner)
    elif getattr(shape, "text_frame", None) is not None:
        if not (shape.is_placeholder and shape.placeholder_format.type in _SLIDE_FURNITURE):
            yield from _lines(shape.text_frame.text)
    elif getattr(shape, "has_table", False) and shape.has_table:
        for row in shape.table.rows:
            cells = [" ".join(cell.text.split()) for cell in row.cells]
            if any(cells):
                yield " | ".join(cell for cell in cells if cell)
    else:
        # SmartArt keeps its text in a separate part that the shape points to.
        for rel_id in shape._element.xpath('.//*[local-name()="relIds"]/@r:dm'):
            diagram = etree.fromstring(
                shape.part.related_part(rel_id).blob, etree.XMLParser(resolve_entities=False)
            )
            for paragraph in diagram.iterfind(f".//{_DRAWING}p"):
                yield from _lines("".join(t.text or "" for t in paragraph.iter(f"{_DRAWING}t")))


def _lines(text: str) -> list[str]:
    """The lines that hold any text."""
    return [line.strip() for line in text.splitlines() if line.strip()]


# ── Excel ──────────────────────────────────

# What is read at most. Anything longer is data for a program, not something to
# ask about, and would flood the index with thousands of near-identical chunks.
_MAX_SHEET_ROWS = 5000
_MAX_WORKBOOK_CHARS = 1_000_000
_MAX_CELL_CHARS = 32_767        # Excel's own limit


def _parse_xlsx(path: Path) -> str:
    """
    Text of every sheet, one line per row.

    Each line makes sense by itself, because a long sheet is cut into chunks and
    only a few of those reach the LLM: rows of a table repeat the column names,
    and rows name their sheet when there are several.
    """
    try:
        _check_unpacked_size(path)
        with closing(_open_workbook(path)) as book:
            sheets = {sheet.title: _sheet_lines(sheet, path) for sheet in book.worksheets}
        sheets = _cut_to_fit({title: lines for title, lines in sheets.items() if lines}, path)
        if len(sheets) == 1:
            [(title, lines)] = sheets.items()
            return "\n".join([f"Sheet: {title}", *lines])
        return "\n\n".join(
            # The exact form matters. With "[2023] Item: …" the re-ranker often put
            # the wrong sheet first; with this, 42 of 42 questions about one sheet found it.
            "\n".join(f"{title}: {line}" for line in lines) for title, lines in sheets.items()
        )

    except Exception as e:
        log.error(f"XLSX parse failed for {path.name}: {e}")
        return ""


def _open_workbook(path: Path) -> openpyxl.Workbook:
    """Open a workbook for reading, with a second try for files openpyxl can't handle."""
    # read_only streams the rows, and keeps the file open until closed.
    # data_only gives results rather than formulas.
    options = {"read_only": True, "data_only": True}
    try:
        book = openpyxl.load_workbook(str(path), **options)
        if book.worksheets:
            return book
        book.close()
    except zipfile.BadZipFile:
        raise
    except Exception as e:
        log.debug(f"{path.name}: trying again without styling: {e}")
    return openpyxl.load_workbook(_simplified_workbook(path), **options)


def _simplified_workbook(path: Path) -> io.BytesIO:
    """
    A copy in memory without what openpyxl trips over: styling that other programs
    write slightly differently, and the namespaces of Excel's "Strict" format.
    Without styling, dates are read as plain numbers; better than nothing.
    """
    copy = io.BytesIO()
    with zipfile.ZipFile(path) as source, zipfile.ZipFile(copy, "w") as target:
        for name in source.namelist():
            if name == "xl/styles.xml":
                continue
            data = source.read(name)
            if name.endswith((".xml", ".rels")):
                for strict, usual in _STRICT_NAMESPACES.items():
                    data = data.replace(strict, usual)
            target.writestr(name, data)
    copy.seek(0)
    return copy


_STRICT_NAMESPACES = {
    b"http://purl.oclc.org/ooxml/spreadsheetml/main":
        b"http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    b"http://purl.oclc.org/ooxml/officeDocument/relationships":
        b"http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}


def _cut_to_fit(sheets: dict[str, list[str]], path: Path) -> dict[str, list[str]]:
    """Shorten the longest sheets until the workbook fits, so none is left out."""
    sizes = {title: sum(map(len, lines)) for title, lines in sheets.items()}
    budget = _MAX_WORKBOOK_CHARS
    fitted = dict(sheets)
    # Shortest first: what a sheet doesn't need goes to the longer ones after it.
    for left, title in zip(range(len(sheets), 0, -1), sorted(sheets, key=sizes.__getitem__)):
        share = budget // left
        if sizes[title] > share:
            total = list(accumulate(map(len, sheets[title])))
            fitted[title] = sheets[title][:max(1, bisect_right(total, share))]
            log.warning(f"{path.name}: only the first {len(fitted[title])} rows of '{title}' are read")
        budget -= min(sizes[title], share)
    return fitted


def _sheet_lines(sheet, path: Path) -> list[str]:
    lines: list[str] = []
    chars = 0
    names: list[str] = []       # column names of the table being read
    has_values = False          # whether that table holds more than text
    after_gap = False
    # Some programs record a wrong size, which would hide rows.
    sheet.reset_dimensions()
    for number, row in enumerate(sheet.iter_rows(values_only=True)):
        # The last limit is for sheets that are mostly empty rows.
        if (
            len(lines) >= _MAX_SHEET_ROWS
            or chars >= _MAX_WORKBOOK_CHARS
            or number >= _MAX_SHEET_ROWS * 20
        ):
            log.warning(f"{path.name}: only the first {len(lines)} rows of '{sheet.title}' are read")
            break
        cells = []
        row_chars = 0
        for value in row:
            cells.append(_cell_text(value) if chars + row_chars < _MAX_WORKBOOK_CHARS else "")
            row_chars += len(cells[-1])
        filled = [cell for cell in cells if cell]
        if not filled:
            after_gap = True
            continue

        # Column names: the first row of three or more texts. With only two, it
        # could just as well be a list of labels and values ("City", "Paris").
        only_text = all(isinstance(value, str) for value in row if value is not None)
        starts_table = only_text and len(filled) >= 3 and (
            not names or (after_gap and has_values)
        )
        if starts_table:
            names, has_values = cells, False
            lines.append(" | ".join(filled))
        else:
            has_values = has_values or not only_text
            lines.append(" | ".join(
                f"{names[i]}: {cell}" if i < len(names) and names[i] else cell
                for i, cell in enumerate(cells) if cell
            ))
        chars += len(lines[-1])
        after_gap = False
    return lines


def _cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M").removesuffix(" 00:00")
    if isinstance(value, float):
        return f"{value:.15g}"          # 0.1 + 0.2 → 0.3, 900.0 → 900
    return " ".join(str(value)[:_MAX_CELL_CHARS].split())


# ── Jupyter notebook ───────────────────────

# Enough for a result or a small table; the rest is usually a training log.
_MAX_OUTPUT_CHARS = 1000
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _parse_notebook(path: Path) -> str:
    """Notes, code and text results of a notebook, without the JSON around them."""
    try:
        notebook = json.loads(path.read_text(encoding="utf-8-sig"))
        # Before version 4, cells sat inside "worksheets" and code was "input".
        cells = notebook.get("cells") or [
            cell for sheet in notebook.get("worksheets", []) for cell in sheet["cells"]
        ]
        parts = []
        for cell in cells:
            parts.append(_joined(cell.get("source") or cell.get("input")))
            parts.extend(_output_text(output) for output in cell.get("outputs", []))
        return "\n\n".join(part.strip() for part in parts if part.strip())

    except Exception as e:
        log.error(f"Notebook parse failed for {path.name}: {e}")
        return ""


def _joined(text: str | list[str] | None) -> str:
    """Notebooks store text as one string or as a list of lines."""
    return text if isinstance(text, str) else "".join(text or [])


def _output_text(output: dict) -> str:
    if output.get("output_type") in ("error", "pyerr"):
        return f"{output.get('ename', '')}: {output.get('evalue', '')}"
    text = _joined(output.get("text") or output.get("data", {}).get("text/plain"))
    text = _ANSI_RE.sub("", text).replace("\r\n", "\n")
    # A progress bar redraws its line after each \r; only the last state counts.
    text = "\n".join(line.rstrip("\r").rsplit("\r", 1)[-1] for line in text.split("\n"))
    if re.fullmatch(r"<[^\n]*>", text.strip()):
        return ""                       # "<Figure size 640x480 with 1 Axes>"
    return text[:_MAX_OUTPUT_CHARS]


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
    elif strategy == ParserStrategy.PPTX:
        text = _parse_pptx(path)
    elif strategy == ParserStrategy.XLSX:
        text = _parse_xlsx(path)
    elif strategy == ParserStrategy.NOTEBOOK:
        text = _parse_notebook(path)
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