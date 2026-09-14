# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  ingestion/ocr.py
#  Optical character recognition for images and scanned PDF pages.
#  Used by ingestion/parser.py when a file has no text layer to extract.
# ─────────────────────────────────────────

import importlib.util
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from threading import Lock
from typing import Any

import yaml
from PIL import Image

from utils.logger import get_logger

log = get_logger(__name__)

# RapidOCR runs PaddleOCR's detection + recognition models through ONNX Runtime:
# accurate on printed text, pure pip install, and no system binary to set up —
# unlike Tesseract, which would break the "clone, pip install, run" story.
_ENGINE_MODULE = "rapidocr_onnxruntime"


@dataclass(frozen=True)
class OCRSettings:
    enabled: bool = True
    images: bool = True
    scanned_pdfs: bool = True
    min_image_side: int = 256      # px — below this it's an icon or thumbnail
    max_image_side: int = 3000     # px — larger images are downscaled before OCR
    min_image_chars: int = 12      # less recognised text than this is noise, not content
    min_page_chars: int = 40       # a PDF page with less text than this is "scanned"
    render_dpi: int = 200
    max_pdf_pages: int = 200
    min_confidence: float = 0.5


@cache
def get_settings() -> OCRSettings:
    """The `ocr:` section of config.yaml, falling back to the defaults above."""
    config_path = Path(__file__).resolve().parents[1] / "config.yaml"
    raw: dict[str, Any] = {}
    if config_path.exists():
        with open(config_path, encoding="utf-8") as f:
            raw = (yaml.safe_load(f) or {}).get("ocr", {}) or {}
    known = OCRSettings.__dataclass_fields__
    return OCRSettings(**{k: v for k, v in raw.items() if k in known})


@cache
def is_available() -> bool:
    """True if OCR is switched on in config AND the engine is installed."""
    if not get_settings().enabled:
        return False
    if importlib.util.find_spec(_ENGINE_MODULE) is None:
        log.warning(
            f"OCR is enabled but '{_ENGINE_MODULE}' is not installed — images and "
            "scanned PDFs will not be indexed. pip install rapidocr_onnxruntime"
        )
        return False
    return True


# ── Engine ─────────────────────────────────

_engine = None
# The watcher runs index_file on debounce timer threads, so two OCR calls can
# overlap. One lock covers both the lazy load and inference: OCR is CPU-bound,
# so running two at once wouldn't finish any sooner anyway.
_engine_lock = Lock()


def _get_engine():
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR
        log.info("Loading OCR engine (RapidOCR)")
        _engine = RapidOCR()
    return _engine


# ── Layout ─────────────────────────────────

# One RapidOCR detection: four (x, y) corners, the text, and a 0–1 confidence.
Detection = tuple[list[list[float]], str, float]


def detections_to_text(detections: list[Detection], min_confidence: float = 0.0) -> str:
    """
    Reassemble detected text boxes into lines, top to bottom and left to right.

    The detector returns one box per text run, and a single visual line can hold
    several runs ("Total due: 1,250.00" ... "Paid"). Boxes whose vertical centres
    fall within half a line-height of each other are joined with a space, so a
    row of a table or form stays one line rather than being split apart.
    """
    boxes = []
    for corners, text, confidence in detections:
        if confidence < min_confidence or not text.strip():
            continue
        ys = [y for _, y in corners]
        boxes.append((
            (min(ys) + max(ys)) / 2,          # vertical centre
            max(ys) - min(ys),                # height
            min(x for x, _ in corners),       # left edge
            text.strip(),
        ))

    lines: list[list[tuple[float, float, float, str]]] = []
    for box in sorted(boxes):
        centre, height = box[0], box[1]
        if lines:
            last = lines[-1]
            line_centre = sum(b[0] for b in last) / len(last)
            line_height = max(b[1] for b in last)
            if abs(centre - line_centre) <= max(height, line_height) / 2:
                last.append(box)
                continue
        lines.append([box])

    return "\n".join(
        " ".join(b[3] for b in sorted(line, key=lambda b: b[2])) for line in lines
    )


# ── Public API ─────────────────────────────

def ocr_image(image: Image.Image) -> str:
    """Recognise the text in an in-memory image. Returns "" if OCR is unavailable."""
    if not is_available():
        return ""
    settings = get_settings()
    image = image.convert("RGB")
    # The detector resizes internally anyway, so a 96 MP camera or dataset image
    # gains nothing from full resolution — it only costs memory and time.
    # thumbnail() keeps the aspect ratio and never upscales.
    image.thumbnail((settings.max_image_side, settings.max_image_side))
    with _engine_lock:
        detections, _ = _get_engine()(image)
    return detections_to_text(detections or [], settings.min_confidence)


def ocr_image_file(path: Path) -> str:
    """
    OCR a standalone image file.

    Images smaller than `min_image_side` on either axis are skipped without
    running the model: across a whole user profile most small images are icons,
    sprites and thumbnails, which hold no readable text and would otherwise
    dominate indexing time.

    A result shorter than `min_image_chars` is discarded: on a photo with no
    writing the detector still finds the odd "shape" that reads as a letter or
    two, and indexing that would only put noise into retrieval.
    """
    settings = get_settings()
    try:
        with Image.open(path) as img:
            if min(img.size) < settings.min_image_side:
                log.debug(f"Image too small to OCR ({img.size[0]}x{img.size[1]}): {path.name}")
                return ""
            # JPEG can decode straight to a reduced size (a no-op for other
            # formats), so a large photo is never inflated to full resolution.
            img.draft("RGB", (settings.max_image_side, settings.max_image_side))
            # A multi-page TIFF is usually a scanned document, so read every
            # page (capped like a PDF); single-frame formats yield one frame.
            frames = min(getattr(img, "n_frames", 1), settings.max_pdf_pages)
            pages = []
            for i in range(frames):
                img.seek(i)
                pages.append(ocr_image(img))
        text = "\n\n".join(p for p in pages if p)
        return text if len(text.strip()) >= settings.min_image_chars else ""
    except Exception as e:
        log.error(f"Image OCR failed for {path.name}: {e}")
        return ""
