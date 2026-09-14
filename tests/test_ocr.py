# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_ocr.py
#  Unit tests for ingestion/ocr.py — line
#  reconstruction, gating, and one end-to-end
#  run of the real engine on a rendered image.
# ─────────────────────────────────────────

import importlib.util
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image, ImageDraw, ImageFont

from ingestion import ocr
from ingestion.parser import parse_file

needs_engine = pytest.mark.skipif(
    importlib.util.find_spec("rapidocr_onnxruntime") is None,
    reason="rapidocr_onnxruntime not installed",
)


@pytest.fixture(autouse=True)
def fresh_settings():
    """get_settings / is_available are cached per process; isolate each test."""
    ocr.get_settings.cache_clear()
    ocr.is_available.cache_clear()
    yield
    ocr.get_settings.cache_clear()
    ocr.is_available.cache_clear()


def _box(x: float, y: float, w: float = 100, h: float = 30) -> list[list[float]]:
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


# ── Line reconstruction ────────────────────

class TestDetectionsToText:

    def test_orders_lines_top_to_bottom(self):
        detections = [
            (_box(0, 100), "second", 0.9),
            (_box(0, 10), "first", 0.9),
        ]
        assert ocr.detections_to_text(detections) == "first\nsecond"

    def test_joins_runs_on_the_same_line_left_to_right(self):
        """A form row split into two boxes must stay one line, in reading order."""
        detections = [
            (_box(600, 12), "Paid", 0.9),
            (_box(0, 10), "Total due: 1,250.00", 0.9),
        ]
        assert ocr.detections_to_text(detections) == "Total due: 1,250.00 Paid"

    def test_drops_low_confidence_text(self):
        detections = [(_box(0, 0), "clear", 0.95), (_box(0, 80), "smudge", 0.2)]
        assert ocr.detections_to_text(detections, min_confidence=0.5) == "clear"

    def test_skips_blank_detections(self):
        assert ocr.detections_to_text([(_box(0, 0), "   ", 0.99)]) == ""

    def test_empty_input(self):
        assert ocr.detections_to_text([]) == ""


# ── Settings and availability ──────────────

class TestGating:

    def test_settings_come_from_config(self):
        settings = ocr.get_settings()
        assert isinstance(settings, ocr.OCRSettings)
        assert settings.render_dpi > 0

    def test_disabled_in_config_means_unavailable(self):
        with patch("ingestion.ocr.get_settings", return_value=ocr.OCRSettings(enabled=False)):
            assert ocr.is_available() is False

    def test_missing_engine_means_unavailable(self):
        with patch("ingestion.ocr.importlib.util.find_spec", return_value=None):
            assert ocr.is_available() is False

    def test_ocr_image_returns_empty_when_unavailable(self):
        with patch("ingestion.ocr.is_available", return_value=False), \
             patch("ingestion.ocr._get_engine") as engine:
            assert ocr.ocr_image(Image.new("RGB", (400, 400))) == ""
        engine.assert_not_called()

    def test_images_unsupported_when_ocr_unavailable(self):
        from utils.file_types import is_supported
        with patch("ingestion.ocr.is_available", return_value=False):
            assert not is_supported("scan.png")
        with patch("ingestion.ocr.is_available", return_value=True):
            assert is_supported("scan.png")


# ── Image files ────────────────────────────

class TestImageFile:

    def test_small_images_are_skipped_without_running_the_model(self, tmp_path):
        icon = tmp_path / "icon.png"
        Image.new("RGB", (64, 64), "white").save(icon)
        with patch("ingestion.ocr.ocr_image") as ocr_image:
            assert ocr.ocr_image_file(icon) == ""
        ocr_image.assert_not_called()

    def test_every_page_of_a_multipage_tiff_is_read(self, tmp_path):
        scan = tmp_path / "contract.tiff"
        pages = [Image.new("RGB", (600, 800), "white") for _ in range(3)]
        pages[0].save(scan, save_all=True, append_images=pages[1:])
        with patch("ingestion.ocr.ocr_image", side_effect=["Clause one", "", "Clause three"]) as ocr_image:
            assert ocr.ocr_image_file(scan) == "Clause one\n\nClause three"
        assert ocr_image.call_count == 3

    def test_a_few_stray_characters_count_as_no_text(self, tmp_path):
        """Photos with no writing still yield the odd false 'letter' — don't index it."""
        photo = tmp_path / "beach.jpg"
        Image.new("RGB", (800, 600), "skyblue").save(photo)
        with patch("ingestion.ocr.ocr_image", return_value="l1 o"):
            assert ocr.ocr_image_file(photo) == ""

    def test_large_images_are_downscaled_before_the_model(self):
        seen = []
        engine = MagicMock(side_effect=lambda img: seen.append(img.size) or ([], 0.0))
        with patch("ingestion.ocr.is_available", return_value=True), \
             patch("ingestion.ocr._get_engine", return_value=engine):
            ocr.ocr_image(Image.new("RGB", (9000, 3000)))
        assert max(seen[0]) == ocr.get_settings().max_image_side
        assert seen[0][0] / seen[0][1] == pytest.approx(3.0, rel=0.01)

    def test_unreadable_image_returns_empty(self, tmp_path):
        broken = tmp_path / "broken.jpg"
        broken.write_bytes(b"not an image")
        assert ocr.ocr_image_file(broken) == ""

    def test_engine_output_is_laid_out(self):
        engine = MagicMock(return_value=([(_box(0, 0), "hello", 0.99)], 0.1))
        with patch("ingestion.ocr.is_available", return_value=True), \
             patch("ingestion.ocr._get_engine", return_value=engine):
            assert ocr.ocr_image(Image.new("RGB", (400, 400))) == "hello"


# ── End to end with the real engine ────────

def _render_text(lines: list[str]) -> Image.Image:
    img = Image.new("RGB", (1200, 120 + 80 * len(lines)), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 40)
    except OSError:
        font = ImageFont.load_default(size=40)
    for i, line in enumerate(lines):
        draw.text((40, 40 + 80 * i), line, fill="black", font=font)
    return img


@needs_engine
class TestRealEngine:

    def test_reads_a_screenshot(self, tmp_path):
        path = tmp_path / "screenshot.png"
        _render_text(["Quarterly invoice 4471", "The Raft leader replicates log entries"]).save(path)
        text = parse_file(path)
        assert "invoice 4471" in text
        assert "Raft leader replicates" in text

    def test_reads_a_scanned_pdf(self, tmp_path):
        """An image-only PDF has no text layer; the words must come from OCR."""
        path = tmp_path / "scan.pdf"
        _render_text(["Paxos proposers need a quorum"]).save(path)
        assert "quorum" in parse_file(path)
