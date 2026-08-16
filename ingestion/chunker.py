# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  ingestion/chunker.py
#  Splits parsed text into overlapping chunks ready for embedding.
# ─────────────────────────────────────────

from dataclasses import dataclass
from pathlib import Path

import yaml
from langchain_text_splitters import RecursiveCharacterTextSplitter

from utils.logger import get_logger

log = get_logger(__name__)


def _load_config() -> dict:
    config_path = Path(__file__).resolve().parents[1] / "config.yaml"
    
    if config_path.exists():
        with open(config_path) as f:
            data = yaml.safe_load(f)
        
        if data is not None:
            chunking_cfg = data.get("chunking", {})
            return chunking_cfg
    return {}


@dataclass
class Chunk:
    """A single text chunk produced by the chunker."""
    text: str
    index: int          # position within the file (0-based)
    char_count: int
    file_path: str      # source file this chunk came from


class Chunker:
    """
    Splits document text into overlapping chunks using LangChain's
    RecursiveCharacterTextSplitter.

    The splitter tries to break on paragraph boundaries first (\n\n),
    then line breaks, then sentences, then spaces — preserving semantic
    coherence as much as possible.

    Usage:
        chunker = Chunker()
        chunks = chunker.split("long document text...", file_path="notes.md")
        for chunk in chunks:
            print(chunk.index, chunk.char_count, chunk.text[:80])
    """

    def __init__(self):
        cfg = _load_config()

        self.chunk_size = cfg.get("chunk_size", 512)
        self.chunk_overlap = cfg.get("chunk_overlap", 50)
        self.separators = cfg.get(
            "separators", ["\n\n", "\n", ". ", " ", ""]
        )

        self._splitter = RecursiveCharacterTextSplitter(
            chunk_size=self.chunk_size,
            chunk_overlap=self.chunk_overlap,
            separators=self.separators,
            length_function=len,        # char-based length
            is_separator_regex=False,
        )

        log.debug(
            f"Chunker ready — size={self.chunk_size} "
            f"overlap={self.chunk_overlap}"
        )

    def split(self, text: str, file_path: str | Path = "") -> list[Chunk]:
        """
        Split text into a list of Chunk objects.

        Args:
            text:      Full document text from the parser.
            file_path: Source path (used for metadata only, not processing).

        Returns:
            List of Chunk objects. Empty list if text is empty or too short.
        """
        if not text or not text.strip():
            log.warning(f"Empty text passed to chunker for {file_path}")
            return []

        raw_chunks = self._splitter.split_text(text)

        # `index` counts KEPT chunks (0,1,2,…) so numbering stays contiguous and
        # matches the manifest. enumerate() over raw_chunks would leave gaps
        # wherever a whitespace-only chunk is dropped.
        chunks: list[Chunk] = []
        for chunk_text in raw_chunks:
            if not chunk_text.strip():   # skip whitespace-only chunks
                continue
            chunks.append(
                Chunk(
                    text=chunk_text,
                    index=len(chunks),
                    char_count=len(chunk_text),
                    file_path=str(file_path),
                )
            )

        total_chars = sum(chunk.char_count for chunk in chunks)
        average_chars = total_chars // len(chunks) if chunks else 0

        log.debug(
            f"Chunked {Path(str(file_path)).name} → "
            f"{len(chunks)} chunks (avg {average_chars} chars)"
        )
        return chunks