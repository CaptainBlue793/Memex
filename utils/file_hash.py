# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  utils/file_hash.py
#  SHA-256 hashing for change detection.
#  Used by ingestion/watcher.py and storage/manifest.py to skip unchanged files.
# ─────────────────────────────────────────

import hashlib
from pathlib import Path

from utils.logger import get_logger

log = get_logger(__name__)

# Read files in 64KB chunks so large files don't blow up RAM.
_CHUNK_BYTES = 65_536


def hash_file(file_path: str | Path) -> str | None:
    """
    Return the SHA-256 hex digest of a file's contents, streaming it in chunks
    so memory stays flat regardless of file size. Returns None if the file
    doesn't exist, isn't a regular file, or can't be read.
    """
    path = Path(file_path)

    if not path.exists():
        log.warning(f"Cannot hash — file not found: {path}")
        return None
    if not path.is_file():
        log.warning(f"Cannot hash — not a file: {path}")
        return None

    hasher = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            while chunk := f.read(_CHUNK_BYTES):
                hasher.update(chunk)
    except PermissionError:
        log.error(f"Permission denied reading file: {path}")
        return None
    except OSError as e:
        log.error(f"OS error hashing file {path}: {e}")
        return None

    digest = hasher.hexdigest()
    log.debug(f"Hashed {path.name} → {digest[:12]}...")
    return digest
