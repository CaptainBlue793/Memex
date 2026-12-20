# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  utils/paths.py
#  Where Memex keeps its data and settings.
#
#  MEMEX_HOME unset (a developer's clone): exactly today's layout — the
#  storage paths in config.yaml as written (relative to where Memex runs)
#  and the .env in the project root.
#
#  MEMEX_HOME set (an installed copy): the data folder the installer chose.
#  The `data/` prefix of every configured storage path maps onto it, and
#  the .env lives there too, so replacing the app folder on an upgrade never
#  touches the user's index or settings.
#
#  Standard library only (plus python-dotenv for load_env), and read on
#  every call — never cached — so tests can switch MEMEX_HOME freely.
# ─────────────────────────────────────────

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def memex_home() -> Path | None:
    """The data folder named by MEMEX_HOME, or None when it is unset or empty."""
    value = os.environ.get("MEMEX_HOME", "").strip()
    return Path(value).expanduser() if value else None


def data_path(configured: str | Path) -> Path:
    """
    Resolve a storage path from config.yaml (e.g. "data/chroma").

    Absolute paths are returned as they are. Without MEMEX_HOME the path is
    returned unchanged. With it, a leading `data` part is replaced by the
    data folder, and any other relative path is placed inside it.
    """
    path = Path(configured)
    home = memex_home()
    if path.is_absolute() or home is None:
        return path
    parts = path.parts
    if parts and parts[0] == "data":
        parts = parts[1:]
    return home.joinpath(*parts)


def env_file() -> Path:
    """The .env holding the user's model choices."""
    home = memex_home()
    return home / ".env" if home is not None else PROJECT_ROOT / ".env"


def load_env() -> None:
    """Load env_file() into os.environ. Variables already set keep their value."""
    from dotenv import load_dotenv
    load_dotenv(env_file())


def settings_file() -> Path | None:
    """<MEMEX_HOME>/settings.yaml — the user's choices — or None without MEMEX_HOME."""
    home = memex_home()
    return home / "settings.yaml" if home is not None else None


def load_user_settings() -> dict:
    """
    The parsed settings.yaml, or {} when there is none.

    A file that can't be read, isn't valid YAML or isn't a mapping also gives
    {} — with a warning — so a broken file falls back to config.yaml instead
    of stopping Memex.
    """
    path = settings_file()
    if path is None or not path.exists():
        return {}
    import yaml
    from utils.logger import get_logger
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
        get_logger(__name__).warning(f"Ignoring {path}: {e}")
        return {}
    if not isinstance(data, dict):
        get_logger(__name__).warning(f"Ignoring {path}: not a mapping of settings")
        return {}
    return data
