# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  utils/logger.py
#  Centralised logging using loguru.
#  Import get_logger() in every module.
# ─────────────────────────────────────────

import sys
from pathlib import Path

from loguru import logger
import os
import yaml

from utils.paths import data_path, load_env

load_env()


def _load_config() -> dict:
    """Load logging config from config.yaml if it exists."""
    config_path = Path(__file__).resolve().parents[1] / "config.yaml"
    if config_path.exists():
        with open(config_path, "r") as f:
            data = yaml.safe_load(f)
        return data.get("logging", {}) if data else {}
    return {}


def setup_logger() -> None:
    """
    Configure loguru globally.
    Called once from main.py at startup.
    All other modules just call get_logger().
    """
    cfg = _load_config()

    log_level = os.getenv("LOG_LEVEL", cfg.get("level", "INFO")).upper()
    log_to_file = cfg.get("log_to_file", True)
    log_file = data_path(cfg.get("log_file", "data/memex.log"))
    rotation = cfg.get("rotation", "10 MB")
    retention = cfg.get("retention", "7 days")

    # Remove default loguru handler
    logger.remove()

    # Console handler — coloured, human-readable
    logger.add(
        sys.stderr,
        level=log_level,
        format=(
            "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> — "
            "<level>{message}</level>"
        ),
        colorize=True,
    )

    # File handler — structured, rotated
    if log_to_file:
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
        logger.add(
            log_file,
            level=log_level,
            format=(
                "{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | "
                "{name}:{function}:{line} — {message}"
            ),
            rotation=rotation,
            retention=retention,
            encoding="utf-8",
        )

    logger.info(f"Memex logger initialised — level={log_level}")


def get_logger(name: str):
    """
    Return a loguru logger bound to the given module name.

    Usage:
        from utils.logger import get_logger
        log = get_logger(__name__)
        log.info("Indexing started")
    """
    return logger.bind(name=name)