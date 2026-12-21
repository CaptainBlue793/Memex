"""Screens 1-5 of the setup wizard: welcome, system check, model, location and folders.

Each page shows the shared WizardState and writes the person's choices back
into it as they make them; the window asks wizard.page_blocks whether Next
is allowed after every change.
"""
from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from pathlib import Path

from PySide6.QtCore import QObject, QStandardPaths, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout, QWidget)

from installer.choices import (EVERYTHING, SIZES_GB, default_folders, folder_setting,
                               ollama_models_dir, space_by_drive)
from installer.ui.theme import GradientTitle
from installer.wizard import DECIDED_LATER, WizardState, _expand, blocking_checks, to_choices
from utils.system_check import TIERS, Check, allowed_tiers, choose_tier

NOMINAL_GB = {"high": 16, "mid": 12, "low": 8}     # what the card's label says, not the MiB threshold


def repolish(widget: QWidget) -> None:
    """Re-apply the stylesheet after a dynamic property changed."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def _add(layout, widget: QWidget) -> QWidget:
    """Add a widget to a page that may already be on screen, and show it now."""
    layout.addWidget(widget)
    widget.show()
    return widget


def _clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()


def _label(text: str = "", name: str | None = None, wrap: bool = False) -> QLabel:
    label = QLabel(text)
    if name:
        label.setObjectName(name)
    label.setWordWrap(wrap)
    return label


class Page(QWidget):
    """A screen: gradient title, muted subtitle, then the page's own body."""

    changed = Signal()
    title = ""
    subtitle = ""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.state: WizardState | None = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)
        self.title_label = GradientTitle(self.title)
        self.subtitle_label = _label(self.subtitle, "subtitle", wrap=True)
        outer.addWidget(self.title_label)
        outer.addWidget(self.subtitle_label)
        outer.addSpacing(10)
        self.body = QVBoxLayout()
        self.body.setSpacing(6)
        outer.addLayout(self.body)
        outer.addStretch(1)

    def enter(self, state: WizardState) -> None:
        self.state = state

    def apply(self, state: WizardState) -> None:
        """Write anything not yet written back into `state` (pages mostly write as they go)."""

    def visible_text(self) -> str:
        parts = []
        for widget in self.findChildren(QWidget):
            if not widget.isVisibleTo(self):
                continue
            if isinstance(widget, (QLabel, QCheckBox, QPushButton)):
                parts.append(widget.text())
            elif isinstance(widget, QLineEdit):
                parts.append(widget.text())
        return "\n".join(p for p in parts if p)


# ── 1 · Welcome ──────────────────────────────────────────────────

class WelcomePage(Page):
    title = "Welcome to Memex"
    subtitle = ("Ask questions about your own files in plain English, and get answers that cite "
                "their sources. Everything runs on your own computer.")
    NEEDS = ("An NVIDIA GPU with 8 GB+ of memory",
             "A recent NVIDIA driver (no CUDA Toolkit needed)",
             "16 GB RAM · about 20 GB free disk",
             "Windows 10/11 or Ubuntu 22.04+")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.body.addWidget(_label("You'll need", "cardTitle"))
        for need in self.NEEDS:
            self.body.addWidget(_label(f"•  {need}", "muted"))


# ── 2 · System check ─────────────────────────────────────────────

class _Bridge(QObject):
    done = Signal(object)


CheckRunner = Callable[[Path], tuple[list[Check], int]]


class CheckPage(Page):
    title = "Checking your computer"
    subtitle = "Looking at your graphics card, memory and disk…"

    def __init__(self, run_checks: CheckRunner, parent=None):
        super().__init__(parent)
        self._run_checks = run_checks
        self._bridge = _Bridge()
        self._bridge.done.connect(self._show)
        self._busy = False
        self.rows = QVBoxLayout()
        self.rows.setSpacing(0)
        self.body.addLayout(self.rows)
        again = QHBoxLayout()
        self.again = QPushButton("Check again")
        self.again.clicked.connect(self.start)
        again.addWidget(self.again)
        again.addStretch(1)
        self.body.addSpacing(6)
        self.body.addLayout(again)

    def enter(self, state: WizardState) -> None:
        super().enter(state)
        if not state.checks and not self._busy:
            self.start()

    def start(self) -> None:
        if self._busy or self.state is None:
            return
        self._busy = True
        self.again.setEnabled(False)
        self.state.checks = []
        self._clear()
        self.subtitle_label.setText(self.subtitle)
        self.changed.emit()
        where = Path(self.state.app_dir or self.state.home)

        def work():
            try:
                result = self._run_checks(where)
            except Exception as e:  # noqa: BLE001 — shown as a failed check
                result = ([Check("error", "System check", "Couldn't run", "block", str(e))], 0)
            self._bridge.done.emit(result)

        threading.Thread(target=work, daemon=True).start()

    def _clear(self) -> None:
        _clear(self.rows)

    def rows_shown(self) -> int:
        return sum(1 for i in range(self.rows.count())
                   if self.rows.itemAt(i).widget() and self.rows.itemAt(i).widget().objectName() == "row")

    def _pill(self, check: Check) -> tuple[str, str]:
        if check.status == "ok":
            return "OK", "ok"
        if check.status == "block" and check.key not in DECIDED_LATER:
            return "Fix", "block"
        if check.key == "ollama" and self.state and self.state.system == "Windows":
            return "Will install", "warn"
        return "Check", "warn"

    def _show(self, result) -> None:
        checks, memory = result
        self._busy = False
        self.again.setEnabled(True)
        if self.state is None:
            return
        self.state.checks, self.state.gpu_memory_mb = list(checks), int(memory)
        self._clear()
        for check in checks:
            row = QFrame()
            row.setObjectName("row")
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 6, 0, 6)
            line.addWidget(_label(check.label, "rowKey"))
            line.addStretch(1)
            line.addWidget(_label(check.value))
            text, status = self._pill(check)
            pill = _label(text, "pill")
            pill.setProperty("status", status)
            line.addWidget(pill)
            _add(self.rows, row)
            if check.fix and check.status != "ok" and text != "Will install":
                fix = check.fix
                if check.key in DECIDED_LATER:
                    fix += " You can pick another drive on the Location screen."
                _add(self.rows, _label(fix, "error" if status == "block" else "faint", wrap=True))
        if blocking_checks(checks):
            self.subtitle_label.setText("Some things need fixing before Memex can install.")
        elif any(c.status == "warn" for c in checks):
            self.subtitle_label.setText("Memex can install. A few notes below.")
        else:
            self.subtitle_label.setText("Everything Memex needs is here.")
        self.changed.emit()


# ── 3 · Model ────────────────────────────────────────────────────

class TierCard(QFrame):
    clicked = Signal(str)

    def __init__(self, tier, parent=None):
        super().__init__(parent)
        self.tier = tier
        self.setObjectName("card")
        self.setProperty("selected", False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        line = QHBoxLayout(self)
        line.setContentsMargins(11, 9, 11, 9)
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(_label(tier.llm, "cardTitle"))
        words.addWidget(_label(f"{tier.label} · needs {NOMINAL_GB[tier.key]} GB · "
                               f"~{SIZES_GB[tier.llm]:g} GB download", "muted"))
        line.addLayout(words)
        line.addStretch(1)
        self.badge = _label("RECOMMENDED", "badge")
        line.addWidget(self.badge)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt name)
        if self.isEnabled() and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.tier.key)
        super().mousePressEvent(event)

    def set_selected(self, on: bool) -> None:
        self.setProperty("selected", on)
        repolish(self)

    def text_shown(self) -> str:
        return " ".join(l.text() for l in self.findChildren(QLabel) if l.isVisibleTo(self))


class SetupPage(Page):
    title = "Pick your answer model"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cards: dict[str, TierCard] = {}
        for tier in TIERS:
            card = TierCard(tier)
            card.clicked.connect(self.select)
            self.cards[tier.key] = card
            self.body.addWidget(card)
        search = SIZES_GB["embedder"] + SIZES_GB["reranker"]
        self.body.addSpacing(4)
        self.body.addWidget(_label(f"Search models (bge-m3 + reranker, ~{search:g} GB) are the same "
                                   "for everyone.", "faint", wrap=True))

    def enter(self, state: WizardState) -> None:
        super().enter(state)
        allowed = allowed_tiers(state.gpu_memory_mb)
        best = choose_tier(state.gpu_memory_mb)
        for tier in TIERS:
            card = self.cards[tier.key]
            card.setEnabled(tier in allowed)
            card.badge.setVisible(tier == best)
            card.setToolTip("" if tier in allowed else "Your graphics card doesn't have enough memory for this one.")
        gb = round(state.gpu_memory_mb / 1024)
        if best is None:
            self.subtitle_label.setText(f"Your {gb} GB GPU is too small for Memex's models.")
        elif best == TIERS[0]:
            self.subtitle_label.setText(f"Your {gb} GB GPU can run the largest one. "
                                        "Smaller is faster, larger answers better.")
        else:
            self.subtitle_label.setText(f"Your {gb} GB GPU can run {best.llm}. Smaller is faster, "
                                        "larger answers better.")
        if state.tier not in allowed:
            state.tier = best
        self._show_selection()

    def select(self, key: str) -> None:
        if self.state is None:
            return
        self.state.tier = next(t for t in TIERS if t.key == key)
        self._show_selection()
        self.changed.emit()

    def _show_selection(self) -> None:
        chosen = self.state.tier.key if self.state and self.state.tier else None
        for key, card in self.cards.items():
            card.set_selected(key == chosen)


# ── 4 · Location ─────────────────────────────────────────────────

class LocationPage(Page):
    title = "Where should Memex go?"
    subtitle = ("The app and your data live apart, so updating or reinstalling never touches "
                "your index.")

    def __init__(self, free_space: Callable[[Path], float], parent=None):
        super().__init__(parent)
        self._free_space = free_space
        self.update_note = _label("Updating the existing install — your index and settings are kept.",
                                  "badge", wrap=True)
        self.body.addWidget(self.update_note)
        self.app_edit = self._field("App and models", self._browse_app)
        self.data_edit = self._field("Your index and data", self._browse_data)
        self.space = QVBoxLayout()
        self.space.setSpacing(2)
        self.body.addLayout(self.space)
        self.body.addSpacing(6)
        self.body.addWidget(_label("Ollama keeps the answer model in its own folder:", "faint"))
        self.ollama_edit = QLineEdit()
        self.ollama_edit.setReadOnly(True)
        self.body.addWidget(self.ollama_edit)
        self.app_edit.textChanged.connect(self._edited)
        self.data_edit.textChanged.connect(self._edited)

    def _field(self, caption: str, browse) -> QLineEdit:
        self.body.addWidget(_label(caption, "muted"))
        line = QHBoxLayout()
        edit = QLineEdit()
        button = QPushButton("Browse…")
        button.clicked.connect(browse)
        line.addWidget(edit, 1)
        line.addWidget(button)
        self.body.addLayout(line)
        return edit

    def _pick(self, start: str) -> Path | None:
        chosen = QFileDialog.getExistingDirectory(self, "Choose a folder", start)
        return Path(chosen) if chosen else None

    def _browse_app(self) -> None:
        chosen = self._pick(self.app_edit.text())
        if chosen:
            if chosen.name.lower() != "memex":
                chosen = chosen / "Memex"
            self.app_edit.setText(str(chosen))

    def _browse_data(self) -> None:
        chosen = self._pick(self.data_edit.text())
        if chosen:
            holds_memex = (chosen / ".env").exists() or (chosen / "chroma").exists()
            if chosen.is_dir() and any(chosen.iterdir()) and not holds_memex:
                chosen = chosen / "Memex data"
            self.data_edit.setText(str(chosen))

    def enter(self, state: WizardState) -> None:
        super().enter(state)
        self.update_note.setVisible(state.upgrade is not None)
        for edit, value in ((self.app_edit, state.app_dir), (self.data_edit, state.data_dir)):
            edit.blockSignals(True)
            edit.setText(str(value) if value else "")
            edit.blockSignals(False)
        models = state.ollama_models or ollama_models_dir(state.system)
        self.ollama_edit.setText(str(models))
        self._refresh()

    def _edited(self) -> None:
        if self.state is None:
            return
        app, data = self.app_edit.text().strip(), self.data_edit.text().strip()
        self.state.app_dir = Path(app) if app else None
        self.state.data_dir = Path(data) if data else None
        self._refresh()
        self.changed.emit()

    def _refresh(self) -> None:
        _clear(self.space)
        state = self.state
        if state is None or not state.tier or not state.app_dir or not state.data_dir \
                or not state.app_dir.is_absolute():
            return
        models = state.ollama_models or ollama_models_dir(state.system)
        need = space_by_drive(to_choices(state, desktop=True, menu=True, launch=True), models,
                              upgrade=state.upgrade is not None)
        state.free_gb = {}
        for drive, gb in need.items():
            where = state.app_dir if Path(state.app_dir.anchor) == drive else models
            try:
                free = float(self._free_space(where))
            except OSError:
                continue
            state.free_gb[drive] = free
            label = _label(f"{drive}  needs ~{gb:.1f} GB · {free:.1f} GB free",
                           "error" if free < gb else "muted")
            _add(self.space, label)


# ── 5 · Folders ──────────────────────────────────────────────────

def _known_folders() -> dict[str, Path]:
    where = {"Documents": QStandardPaths.StandardLocation.DocumentsLocation,
             "Desktop": QStandardPaths.StandardLocation.DesktopLocation,
             "Downloads": QStandardPaths.StandardLocation.DownloadLocation,
             "Pictures": QStandardPaths.StandardLocation.PicturesLocation}
    found = {}
    for label, location in where.items():
        path = QStandardPaths.writableLocation(location)
        if path:
            found[label] = Path(path)
    return found


class FoldersPage(Page):
    title = "What should Memex read?"
    subtitle = "Memex reads only the folders ticked here. You can change this later."

    def __init__(self, known_folders: Mapping[str, Path] | None = None, parent=None):
        super().__init__(parent)
        self._known = known_folders
        self.boxes: dict[str, QCheckBox] = {}
        self._paths: dict[str, Path] = {}
        self.list = QVBoxLayout()
        self.list.setSpacing(4)
        self.body.addLayout(self.list)
        self.everything = QCheckBox("Everything in my profile")
        self.everything.toggled.connect(self._everything_toggled)
        self.body.addWidget(self.everything)
        add = QHBoxLayout()
        self.add_button = QPushButton("Add folder…")
        self.add_button.clicked.connect(self._add_folder)
        add.addWidget(self.add_button)
        add.addStretch(1)
        self.body.addSpacing(4)
        self.body.addLayout(add)

    def _add_box(self, label: str, path: Path, ticked: bool) -> None:
        box = QCheckBox(label if label in (path.name, str(path)) else f"{label}  ({path})")
        box.setToolTip(str(path))
        box.setChecked(ticked)
        box.toggled.connect(self._toggled)
        self.boxes[label] = box
        self._paths[label] = path
        _add(self.list, box)

    def enter(self, state: WizardState) -> None:
        super().enter(state)
        if not self.boxes:
            known = _known_folders() if self._known is None else self._known
            chosen = list(state.folders)          # an update starts from what Memex reads today
            for label, path, ticked in default_folders(state.home, known):
                setting = folder_setting(path, state.home)
                self._add_box(label, path, (setting in chosen) if chosen else ticked)
                if setting in chosen:
                    chosen.remove(setting)
            for folder in chosen:
                if folder != EVERYTHING:
                    path = _expand(folder, state.home)
                    self._add_box(str(path), path, True)
            self.everything.setText(f"Everything in my profile ({state.home})")
            if EVERYTHING in state.folders:
                self.everything.setChecked(True)
        self.apply(state)
        self.changed.emit()

    def _add_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Choose a folder for Memex to read")
        if not chosen:
            return
        path = Path(chosen)
        label = str(path)
        if label in self.boxes:
            self.boxes[label].setChecked(True)
            return
        self._add_box(label, path, True)
        self._toggled()

    def _everything_toggled(self, on: bool) -> None:
        for box in self.boxes.values():
            box.setEnabled(not on)
        self._toggled()

    def _toggled(self, *_) -> None:
        if self.state is not None:
            self.apply(self.state)
            self.changed.emit()

    def apply(self, state: WizardState) -> None:
        if self.everything.isChecked():
            state.folders = [EVERYTHING]
            return
        state.folders = [folder_setting(self._paths[label], state.home)
                         for label, box in self.boxes.items() if box.isChecked()]
