"""What the person chose, how much room it needs, and the files Install writes.

No Qt and no third-party packages here: this module runs inside the
installer, which carries only the standard library and PySide6.
"""
from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from utils.system_check import EMBED_MODEL, RERANKER_MODEL, Tier


@dataclass
class InstallChoices:
    tier: Tier
    app_dir: Path
    data_dir: Path
    folders: list[str]            # as written to settings.yaml, e.g. "~/Documents" or an absolute path
    desktop_shortcut: bool = True
    start_menu: bool = True       # Linux: the applications-menu .desktop entry
    launch_now: bool = True


def _home(system: str, env: Mapping[str, str]) -> Path:
    key = "USERPROFILE" if system == "Windows" else "HOME"
    return Path(env[key]) if env.get(key) else Path.home()


def default_dirs(system: str, env: Mapping[str, str] | None = None) -> tuple[Path, Path]:
    """The suggested (app folder, data folder) for this platform."""
    env = os.environ if env is None else env
    if system == "Windows":
        local = Path(env["LOCALAPPDATA"]) if env.get("LOCALAPPDATA") \
            else _home(system, env) / "AppData" / "Local"
        return local / "Programs" / "Memex", local / "Memex" / "data"
    base = _home(system, env) / ".local" / "share" / "memex"
    return base / "app", base / "data"


EVERYTHING = "~"                  # the "Everything in my profile" choice
_FOLDERS = (("Documents", True), ("Desktop", True), ("Downloads", False), ("Pictures", False))


def default_folders(home: Path, known: Mapping[str, Path] | None = None
                    ) -> list[tuple[str, Path, bool]]:
    """(label, path, ticked) for the usual folders that exist.

    `known` gives the real location of a folder when the system moved it
    (OneDrive moves Documents and Desktop on many Windows PCs); the UI
    fills it from Qt. Otherwise the folder is looked for under `home`.
    """
    known = known or {}
    out = []
    for label, ticked in _FOLDERS:
        path = Path(known.get(label) or home / label)
        if path.is_dir():
            out.append((label, path, ticked))
    return out


def folder_setting(path: Path, home: Path) -> str:
    """How a chosen folder is written to settings.yaml: "~/..." when under home."""
    try:
        rel = Path(path).relative_to(home)
    except ValueError:
        return str(path)
    return "~" if rel == Path(".") else "~/" + rel.as_posix()


# Sizes measured 2026-12-20, rounded up to 0.5 GB:
#   python  — .venv after `uv sync --no-dev` (5.2 GB, torch cu128 is most of it)
#             plus uv's managed CPython 3.12 (~0.1 GB)
#   embedder / reranker — the files SentenceTransformer / CrossEncoder fetch
#             (2.27 GB weights + tokenizer each, from the Hub's file list)
#   qwen3:* — layer sizes in Ollama's registry manifests (9.28 / 5.23 / 2.50 GB)
SIZES_GB: dict[str, float] = {
    "python": 5.5,
    "embedder": 2.5,
    "reranker": 2.5,
    "qwen3:14b": 9.5,
    "qwen3:8b": 5.5,
    "qwen3:4b": 2.5,
}
UPGRADE_GB = 1.0                  # new source files and any changed packages


def space_needed_gb(tier: Tier, *, upgrade: bool = False) -> float:
    """Room needed in the app folder. The answer model goes to Ollama's folder (see space_by_drive)."""
    if upgrade:
        return UPGRADE_GB
    return SIZES_GB["python"] + SIZES_GB["embedder"] + SIZES_GB["reranker"]


def _anchor(path: Path) -> Path:
    return Path(Path(path).anchor or "/")


def space_by_drive(choices: InstallChoices, ollama_models: Path, *,
                   upgrade: bool = False) -> dict[Path, float]:
    """Drive (anchor) → GB needed there."""
    need: dict[Path, float] = {}
    for where, gb in ((choices.app_dir, space_needed_gb(choices.tier, upgrade=upgrade)),
                      (ollama_models, SIZES_GB.get(choices.tier.llm, 0.0))):
        drive = _anchor(where)
        need[drive] = need.get(drive, 0.0) + gb
    return need


# ── <data>/.env ──────────────────────────────────────────────────

def model_env(tier: Tier) -> dict[str, str]:
    return {
        "OLLAMA_MODEL": tier.llm,
        "EMBED_MODEL": EMBED_MODEL,
        "RERANKER_MODEL": RERANKER_MODEL,
        "OLLAMA_NUM_CTX": str(tier.num_ctx),
    }


_ENV_KEY = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")


def update_env(existing: str, values: dict[str, str]) -> str:
    """Set KEY=value for each of `values`; every other line, comments included, is kept."""
    out: list[str] = []
    written: set[str] = set()
    for line in existing.splitlines():
        m = _ENV_KEY.match(line)
        key = m.group(1) if m else None
        if key in values:
            if key not in written:          # replace the first, drop repeats
                out.append(f"{key}={values[key]}")
                written.add(key)
            continue
        out.append(line)
    out.extend(f"{k}={v}" for k, v in values.items() if k not in written)
    return "\n".join(out) + "\n"


# ── <data>/settings.yaml ─────────────────────────────────────────

def _watch_block(folders: list[str]) -> list[str]:
    # JSON strings are valid double-quoted YAML scalars, so no YAML library is needed.
    return ["watch:", "  directories:"] + [f"    - {json.dumps(f, ensure_ascii=False)}" for f in folders]


def update_settings(existing: str, folders: list[str]) -> str:
    """YAML text with watch.directories = folders; other top-level keys are kept."""
    out: list[str] = []
    placed = False
    in_watch = False
    for line in existing.splitlines():
        top_level = bool(line) and not line[0].isspace()
        if top_level:
            in_watch = bool(re.match(r"watch\s*:", line))
            if in_watch and not placed:
                out.extend(_watch_block(folders))
                placed = True
        if not in_watch:
            out.append(line)
    if not placed:
        out.extend(_watch_block(folders))
    return "\n".join(out) + "\n"


def read_settings_folders(text: str) -> list[str] | None:
    """watch.directories from settings.yaml text, or None if it has none.

    Reads what update_settings writes (and plain hand-written lists) without PyYAML.
    """
    lines = text.splitlines()
    in_watch = in_dirs = False
    found: list[str] | None = None

    def scalar(raw: str) -> str:
        raw = raw.strip()
        if raw.startswith('"'):
            return json.loads(raw)
        if raw.startswith("'") and raw.endswith("'"):
            return raw[1:-1].replace("''", "'")
        return raw

    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line[0].isspace():
            in_watch = bool(re.match(r"watch\s*:", line))
            in_dirs = False
            continue
        if not in_watch:
            continue
        m = re.match(r"\s+directories\s*:\s*(.*)$", line)
        if m:
            in_dirs = True
            found = []
            rest = m.group(1).strip()
            if rest.startswith("["):
                try:
                    found = [str(x) for x in json.loads(rest)]
                except ValueError:
                    found = [scalar(x) for x in rest.strip("[]").split(",") if x.strip()]
                in_dirs = False
            continue
        item = re.match(r"\s+-\s+(.*)$", line)
        if in_dirs and item:
            found.append(scalar(item.group(1)))
        elif in_dirs:
            in_dirs = False
    return found


# ── <app>/install.json ───────────────────────────────────────────

RECORD_FILE = "install.json"
# Written first by a fresh install and removed when it finishes: a folder holding it is
# a half-made install (power cut, killed process) that setup may reuse or remove.
INSTALLING_MARKER = ".memex-installing"


@dataclass
class InstallRecord:
    version: str
    data_dir: str
    tier: str
    files: list[str] = field(default_factory=list)
    installed_at: str = ""
    shortcuts: list[str] = field(default_factory=list)   # removed again on uninstall


def read_record(app_dir: Path) -> InstallRecord | None:
    """The record of an earlier install, or None if missing or unreadable."""
    try:
        data = json.loads((Path(app_dir) / RECORD_FILE).read_text(encoding="utf-8"))
        known = {f.name for f in fields(InstallRecord)}     # a newer version may add keys
        record = InstallRecord(**{k: v for k, v in data.items() if k in known})
    except (OSError, ValueError, TypeError, AttributeError):   # AttributeError: not a JSON object
        return None
    if not isinstance(record.files, list) or not isinstance(record.data_dir, str):
        return None
    return record


def write_record(app_dir: Path, record: InstallRecord) -> None:
    path = Path(app_dir) / RECORD_FILE
    path.write_text(json.dumps(asdict(record), indent=2, ensure_ascii=False), encoding="utf-8")


def ollama_models_dir(system: str, env: Mapping[str, str] | None = None) -> Path:
    """Where Ollama keeps its models: OLLAMA_MODELS if set, else ~/.ollama/models."""
    env = os.environ if env is None else env
    if env.get("OLLAMA_MODELS"):
        return Path(env["OLLAMA_MODELS"])
    return _home(system, env) / ".ollama" / "models"
