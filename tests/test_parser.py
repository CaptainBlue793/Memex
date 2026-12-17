# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_parser.py
#  Unit tests for ingestion/parser.py
# ─────────────────────────────────────────

import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock

from ingestion.parser import parse_file


# ── Fixtures ───────────────────────────────

@pytest.fixture
def tmp_txt(tmp_path):
    """Create a temporary plain text file."""
    f = tmp_path / "notes.txt"
    f.write_text("Hello from Memex.\n\nThis is a test note.", encoding="utf-8")
    return f


@pytest.fixture
def tmp_md(tmp_path):
    """Create a temporary markdown file."""
    f = tmp_path / "readme.md"
    f.write_text("# Title\n\nSome **markdown** content here.", encoding="utf-8")
    return f


@pytest.fixture
def tmp_py(tmp_path):
    """Create a temporary Python file."""
    f = tmp_path / "script.py"
    f.write_text("def hello():\n    return 'world'\n", encoding="utf-8")
    return f


@pytest.fixture
def tmp_unsupported(tmp_path):
    """Create a file with an unsupported extension."""
    f = tmp_path / "archive.zip"
    f.write_bytes(b"PK\x03\x04")
    return f


# ── Plain text tests ───────────────────────

class TestPlainTextParser:

    def test_parses_txt_file(self, tmp_txt):
        text = parse_file(tmp_txt)
        assert "Hello from Memex" in text
        assert "This is a test note" in text

    def test_parses_markdown_file(self, tmp_md):
        text = parse_file(tmp_md)
        assert "Title" in text
        assert "markdown" in text

    def test_parses_python_file(self, tmp_py):
        text = parse_file(tmp_py)
        assert "def hello" in text
        assert "world" in text

    def test_returns_string(self, tmp_txt):
        result = parse_file(tmp_txt)
        assert isinstance(result, str)

    def test_normalises_excess_blank_lines(self, tmp_path):
        f = tmp_path / "spaced.txt"
        f.write_text("Line one\n\n\n\n\nLine two", encoding="utf-8")
        text = parse_file(f)
        assert "\n\n\n" not in text  # collapsed to max 2

    def test_strips_leading_trailing_whitespace(self, tmp_path):
        f = tmp_path / "padded.txt"
        f.write_text("   \n\n  actual content  \n\n   ", encoding="utf-8")
        text = parse_file(f)
        assert text == text.strip()


# ── PDF tests ──────────────────────────────

class TestPDFParser:

    def test_parses_pdf(self, tmp_path):
        """Smoke test using pdfminer on a real minimal PDF."""
        # We mock pdfminer to avoid needing a real PDF fixture
        with patch("ingestion.parser.extract_text", return_value="PDF content here"):
            f = tmp_path / "doc.pdf"
            f.write_bytes(b"%PDF-1.4")  # minimal PDF magic bytes
            text = parse_file(f)
        assert "PDF content here" in text

    def test_returns_empty_string_on_pdf_error(self, tmp_path):
        with patch("ingestion.parser.extract_text", side_effect=Exception("corrupt")):
            f = tmp_path / "bad.pdf"
            f.write_bytes(b"%PDF-bad")
            text = parse_file(f)
        assert text == ""

    def test_text_layer_pdf_is_not_ocrd(self, tmp_path):
        """A PDF with plenty of real text must never pay for OCR."""
        f = tmp_path / "typed.pdf"
        _make_pdf(f, pages=1)
        with patch("ingestion.parser.extract_text", return_value="word " * 200), \
             patch("ingestion.parser.ocr.ocr_image") as ocr_image:
            text = parse_file(f)
        ocr_image.assert_not_called()
        assert text.startswith("word")

    def test_scanned_pdf_falls_back_to_ocr_per_page(self, tmp_path):
        f = tmp_path / "scan.pdf"
        _make_pdf(f, pages=2)
        with patch("ingestion.parser.extract_text", return_value=""), \
             patch("ingestion.parser.ocr.is_available", return_value=True), \
             patch("ingestion.parser.ocr.ocr_image", side_effect=["page one", "page two"]) as ocr_image:
            text = parse_file(f)
        assert ocr_image.call_count == 2
        assert text == "page one\n\npage two"

    def test_scanned_pdf_keeps_miner_text_when_ocr_unavailable(self, tmp_path):
        f = tmp_path / "scan.pdf"
        _make_pdf(f, pages=1)
        with patch("ingestion.parser.extract_text", return_value="tiny"), \
             patch("ingestion.parser.ocr.is_available", return_value=False):
            assert parse_file(f) == "tiny"


def _make_pdf(path: Path, pages: int) -> None:
    """A real, image-only PDF (no text layer) — what a scanner produces."""
    from PIL import Image
    Image.init()    # writing a PDF needs the JPEG plugin, which Pillow loads lazily
    frames = [Image.new("RGB", (400, 500), "white") for _ in range(pages)]
    frames[0].save(path, save_all=True, append_images=frames[1:])


# ── Image tests ────────────────────────────

class TestImageParser:

    def test_image_routes_to_ocr(self, tmp_path):
        f = tmp_path / "whiteboard.png"
        f.write_bytes(b"\x89PNG\r\n\x1a\n")
        with patch("ingestion.parser.ocr.ocr_image_file", return_value="Sprint goals") as ocr_file:
            text = parse_file(f)
        ocr_file.assert_called_once_with(f)
        assert text == "Sprint goals"


# ── DOCX tests ─────────────────────────────

class TestDOCXParser:

    def test_parses_docx(self, tmp_path):
        mock_doc = MagicMock()
        mock_doc.paragraphs = [
            MagicMock(text="First paragraph."),
            MagicMock(text="Second paragraph."),
        ]
        with patch("ingestion.parser.docx.Document", return_value=mock_doc):
            f = tmp_path / "report.docx"
            f.write_bytes(b"PK\x03\x04")  # ZIP magic bytes (docx is a zip)
            text = parse_file(f)
        assert "First paragraph" in text
        assert "Second paragraph" in text

    def test_returns_empty_string_on_docx_error(self, tmp_path):
        with patch("ingestion.parser.docx.Document", side_effect=Exception("bad docx")):
            f = tmp_path / "bad.docx"
            f.write_bytes(b"not a real docx")
            text = parse_file(f)
        assert text == ""


# ── Edge cases ─────────────────────────────

class TestParserEdgeCases:

    def test_returns_empty_for_missing_file(self, tmp_path):
        result = parse_file(tmp_path / "nonexistent.txt")
        assert result == ""

    def test_returns_empty_for_unsupported_type(self, tmp_unsupported):
        result = parse_file(tmp_unsupported)
        assert result == ""

    def test_returns_empty_for_directory(self, tmp_path):
        result = parse_file(tmp_path)
        assert result == ""

    def test_accepts_string_path(self, tmp_txt):
        result = parse_file(str(tmp_txt))
        assert isinstance(result, str)
        assert len(result) > 0

    def test_accepts_path_object(self, tmp_txt):
        result = parse_file(Path(tmp_txt))
        assert isinstance(result, str)
        assert len(result) > 0