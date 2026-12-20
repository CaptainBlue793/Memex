"""The wizard's screens in order, and what stops the person from pressing Next. No Qt."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from installer.choices import (INSTALLING_MARKER, RECORD_FILE, InstallChoices, InstallRecord,
                               ollama_models_dir, space_by_drive)
from installer.ollama_setup import LINUX_INSTALL
from utils.system_check import Check, Tier, allowed_tiers

PAGES = ("welcome", "check", "setup", "location", "folders", "install", "finish")
RAIL_LABELS = ("Welcome", "System check", "Setup", "Location", "Folders", "Install", "Finish")


@dataclass
class WizardState:
    system: str
    checks: list[Check] = field(default_factory=list)
    gpu_memory_mb: int = 0
    tier: Tier | None = None
    app_dir: Path | None = None
    data_dir: Path | None = None
    free_gb: dict[Path, float] = field(default_factory=dict)   # filled by the location page
    folders: list[str] = field(default_factory=list)
    upgrade: InstallRecord | None = None
    home: Path = field(default_factory=Path.home)
    ollama_models: Path | None = None


def _inside(child: Path, parent: Path) -> bool:
    try:
        return Path(os.path.abspath(child)).is_relative_to(os.path.abspath(parent))
    except ValueError:
        return False


def _expand(folder: str, home: Path) -> Path:
    if folder == "~" or folder.startswith(("~/", "~\\")):
        return home / folder[2:] if len(folder) > 1 else home
    return Path(folder)


# Free space is judged per drive on the Location screen, where the person can pick another
# drive and where an update needs far less; on the check screen it is only a note.
DECIDED_LATER = ("disk",)


def blocking_checks(checks: list[Check]) -> list[Check]:
    """The checks that stop setup on the check screen."""
    return [c for c in checks if c.status == "block" and c.key not in DECIDED_LATER]


def _check_blocks(state: WizardState) -> str | None:
    if not state.checks:
        return "Checking your computer…"
    if any(c.status == "block" for c in blocking_checks(state.checks)):
        return "Fix the items marked in red, then press Check again."
    ollama = next((c for c in state.checks if c.key == "ollama"), None)
    if state.system != "Windows" and ollama is not None and ollama.status != "ok":
        return f"Install Ollama first ({LINUX_INSTALL}), start it, then press Check again."
    return None


def _setup_blocks(state: WizardState) -> str | None:
    if state.tier is None:
        return "Choose a model."
    if state.tier not in allowed_tiers(state.gpu_memory_mb):
        return f"Your graphics card doesn't have enough memory for {state.tier.llm}."
    return None


def _location_blocks(state: WizardState) -> str | None:
    app, data = state.app_dir, state.data_dir
    if not app or not str(app).strip():
        return "Choose where to install Memex."
    if not data or not str(data).strip():
        return "Choose where Memex keeps your index and settings."
    if not Path(app).is_absolute() or not Path(data).is_absolute():
        return "Use a full path for both folders, starting with a drive or /."
    if _inside(data, app) or _inside(app, data):
        return "Keep the data folder outside the app folder (and the other way round), " \
               "so updates and uninstalling never touch your index."
    app = Path(app)
    if app.is_dir() and any(app.iterdir()) and not (app / RECORD_FILE).is_file() \
            and not (app / INSTALLING_MARKER).is_file():
        return "That app folder isn't empty. Choose a new or empty folder."
    if state.tier is not None:
        models = state.ollama_models or ollama_models_dir(state.system)
        need = space_by_drive(to_choices(state, desktop=True, menu=True, launch=True), models,
                              upgrade=state.upgrade is not None)
        for drive, gb in need.items():
            free = state.free_gb.get(drive)
            if free is not None and free < gb:
                return f"Not enough space on {drive}: Memex needs {gb:.1f} GB there, {free:.1f} GB free."
    return None


def _folders_blocks(state: WizardState) -> str | None:
    if not state.folders:
        return "Choose at least one folder for Memex to read."
    for folder in state.folders:
        path = _expand(folder, state.home)
        for own in (state.app_dir, state.data_dir):
            if own and _inside(path, own):
                return f"{folder} is inside Memex's own folder, which Memex never reads. Choose another."
    return None


_RULES = {"check": _check_blocks, "setup": _setup_blocks,
          "location": _location_blocks, "folders": _folders_blocks}


def page_blocks(page: str, state: WizardState) -> str | None:
    """None if Next is allowed on `page`; otherwise the reason, shown under the buttons."""
    rule = _RULES.get(page)
    return rule(state) if rule else None


def next_label(page: str) -> str:
    return {"folders": "Install", "finish": "Finish"}.get(page, "Next")


def to_choices(state: WizardState, *, desktop: bool, menu: bool, launch: bool) -> InstallChoices:
    assert state.tier and state.app_dir and state.data_dir, "the earlier pages fill these in"
    return InstallChoices(tier=state.tier, app_dir=Path(state.app_dir), data_dir=Path(state.data_dir),
                          folders=list(state.folders), desktop_shortcut=desktop,
                          start_menu=menu, launch_now=launch)
