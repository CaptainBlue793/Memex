# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_utils.py
#  Unit tests for utils/file_hash.py,
#  utils/file_types.py and utils/logger.py
# ─────────────────────────────────────────

import hashlib
import sys
from unittest.mock import patch

import pytest

from utils import file_hash, logger
from utils.file_types import (
    EXTENSION_MAP,
    ParserStrategy,
    get_parser_strategy,
    is_supported,
    supported_extensions,
)


# ── file_hash ──────────────────────────────

class TestHashFile:

    def test_matches_hashlib_sha256(self, tmp_path):
        f = tmp_path / "note.md"
        f.write_bytes(b"remember the milk")
        assert file_hash.hash_file(f) == hashlib.sha256(b"remember the milk").hexdigest()

    def test_streams_files_larger_than_one_read(self, tmp_path):
        """Content spanning several 64 KB reads must hash as one continuous stream."""
        data = bytes(range(256)) * 1000          # ~256 KB, four reads
        f = tmp_path / "big.bin"
        f.write_bytes(data)
        assert file_hash.hash_file(f) == hashlib.sha256(data).hexdigest()

    def test_changes_when_content_changes(self, tmp_path):
        f = tmp_path / "note.md"
        f.write_text("v1", encoding="utf-8")
        before = file_hash.hash_file(f)
        f.write_text("v2", encoding="utf-8")
        assert file_hash.hash_file(f) != before

    def test_accepts_string_path(self, tmp_path):
        f = tmp_path / "note.md"
        f.write_bytes(b"x")
        assert file_hash.hash_file(str(f)) == file_hash.hash_file(f)

    def test_missing_file_returns_none(self, tmp_path):
        assert file_hash.hash_file(tmp_path / "gone.md") is None

    def test_directory_returns_none(self, tmp_path):
        assert file_hash.hash_file(tmp_path) is None

    @pytest.mark.parametrize("error", [PermissionError("locked"), OSError("io")])
    def test_unreadable_file_returns_none(self, tmp_path, error):
        f = tmp_path / "locked.md"
        f.write_bytes(b"x")
        with patch("builtins.open", side_effect=error):
            assert file_hash.hash_file(f) is None


# ── file_types ─────────────────────────────

class TestFileTypes:

    @pytest.mark.parametrize("name, strategy", [
        ("report.pdf", ParserStrategy.PDF),
        ("letter.docx", ParserStrategy.DOCX),
        ("notes.md", ParserStrategy.PLAIN_TEXT),
        ("main.py", ParserStrategy.PLAIN_TEXT),
        ("scan.jpeg", ParserStrategy.IMAGE),
        ("plan.pptx", ParserStrategy.PPTX),
        ("budget.xlsx", ParserStrategy.XLSX),
        ("budget.xlsm", ParserStrategy.XLSX),
        ("study.ipynb", ParserStrategy.NOTEBOOK),
        # What Office leaves next to a file while it's open; it holds no content.
        ("~$budget.xlsx", ParserStrategy.UNSUPPORTED),
        ("~$letter.docx", ParserStrategy.UNSUPPORTED),
        ("archive.zip", ParserStrategy.UNSUPPORTED),
        ("Makefile", ParserStrategy.UNSUPPORTED),
    ])
    def test_strategy_by_extension(self, name, strategy):
        assert get_parser_strategy(name) == strategy

    def test_extension_match_is_case_insensitive(self):
        assert get_parser_strategy("SCAN.PDF") == ParserStrategy.PDF

    @pytest.mark.parametrize("name", [".env", "legacy.doc", "legacy.xls", "legacy.ppt", "id_rsa", "clip.gif"])
    def test_deliberately_unsupported(self, name):
        """Secrets, legacy .doc and GIFs are excluded on purpose (see EXTENSION_MAP)."""
        assert not is_supported(name)

    def test_text_types_are_supported_regardless_of_ocr(self):
        with patch("ingestion.ocr.is_available", return_value=False):
            assert is_supported("notes.md")
            assert is_supported("report.pdf")

    def test_supported_extensions_sorted_and_complete(self):
        with patch("ingestion.ocr.is_available", return_value=True):
            exts = supported_extensions()
        assert exts == sorted(exts)
        assert set(exts) == set(EXTENSION_MAP)

    def test_supported_extensions_drop_images_without_ocr(self):
        with patch("ingestion.ocr.is_available", return_value=False):
            exts = supported_extensions()
        assert ".png" not in exts
        assert ".md" in exts


# ── logger ─────────────────────────────────

class TestLogger:

    @pytest.fixture(autouse=True)
    def restore_default_handlers(self):
        yield
        # setup_logger() replaces loguru's global handlers; don't leak a file
        # handler pointing into tmp_path into the rest of the session.
        # Put back loguru's own default: DEBUG to stderr.
        logger.logger.remove()
        logger.logger.add(sys.stderr, level="DEBUG")

    def test_get_logger_binds_module_name(self):
        records = []
        handler = logger.logger.add(records.append, format="{message}")
        try:
            logger.get_logger("memex.test").info("hello")
        finally:
            logger.logger.remove(handler)
        assert records[0].record["extra"]["name"] == "memex.test"

    def test_setup_writes_to_configured_file(self, tmp_path, monkeypatch):
        log_file = tmp_path / "logs" / "memex.log"
        monkeypatch.delenv("LOG_LEVEL", raising=False)
        with patch.object(logger, "_load_config", return_value={
            "level": "DEBUG", "log_to_file": True, "log_file": str(log_file),
        }):
            logger.setup_logger()
        logger.get_logger("t").debug("written to disk")
        logger.logger.remove()                   # flush + release the file
        assert "written to disk" in log_file.read_text(encoding="utf-8")

    def test_env_level_overrides_config(self, tmp_path, monkeypatch):
        log_file = tmp_path / "memex.log"
        monkeypatch.setenv("LOG_LEVEL", "error")
        with patch.object(logger, "_load_config", return_value={
            "level": "DEBUG", "log_file": str(log_file),
        }):
            logger.setup_logger()
        logger.get_logger("t").info("should be filtered")
        logger.get_logger("t").error("should appear")
        logger.logger.remove()
        text = log_file.read_text(encoding="utf-8")
        assert "should appear" in text
        assert "should be filtered" not in text

    def test_file_logging_can_be_disabled(self, tmp_path, monkeypatch):
        log_file = tmp_path / "memex.log"
        monkeypatch.delenv("LOG_LEVEL", raising=False)
        with patch.object(logger, "_load_config", return_value={
            "log_to_file": False, "log_file": str(log_file),
        }):
            logger.setup_logger()
        logger.get_logger("t").warning("console only")
        assert not log_file.exists()

    def test_load_config_reads_logging_section(self):
        cfg = logger._load_config()
        assert "level" in cfg
