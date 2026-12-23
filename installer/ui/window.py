"""The setup window: the step rail on the left, the current screen, and Back / Next / Cancel."""
from __future__ import annotations

import platform
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from installer.choices import InstallChoices
from installer.desktop import memex_running
from installer.ui.pages import (CheckPage, FoldersPage, LocationPage, Page, SetupPage, WelcomePage,
                                repolish)
from installer.ui.progress import FinishPage, InstallPage
from installer.ui.theme import load_fonts, stylesheet, tick_icon, window_mode
from installer.wizard import PAGES, RAIL_LABELS, WizardState, next_label, page_blocks, to_choices
from utils import system_check

ASSETS = Path(__file__).resolve().parent.parent / "assets"
REPO_FONTS = Path(__file__).resolve().parents[2] / "ui" / "static" / "fonts"


def default_run_checks(where: Path) -> tuple[list[system_check.Check], int]:
    gpus = system_check.detect_gpus()
    gpu = system_check.best_gpu(gpus)
    return system_check.run_checks(where, gpus=gpus), (gpu.memory_mb if gpu else 0)


class PlaceholderPage(Page):
    """Stands in for screens 6 and 7 until they are built."""

    def __init__(self, title: str, parent=None):
        self.title = title
        super().__init__(parent)


class SetupWindow(QWidget):
    def __init__(self, state: WizardState, *,
                 run_checks: Callable[[Path], tuple[list, int]] = default_run_checks,
                 start_install: Callable[[InstallChoices], None] | None = None,
                 free_space: Callable[[Path], float] = system_check._free_disk_gb,
                 known_folders: Mapping[str, Path] | None = None,
                 font_dir: Path | None = REPO_FONTS,
                 install_page: Page | None = None, finish_page: Page | None = None,
                 is_running: Callable[[], bool] = memex_running):
        super().__init__()
        self.state = state
        self._is_running = is_running
        self._closing = False
        if start_install is None and isinstance(install_page, InstallPage):
            start_install = install_page.start
        self._start_install = start_install or (lambda choices: None)
        self.setObjectName("window")
        self.setWindowTitle("Memex Setup")
        if (ASSETS / "memex.ico").is_file():
            self.setWindowIcon(QIcon(str(ASSETS / "memex.ico")))
        sans, mono = load_fonts(font_dir)
        mode = window_mode()
        self.setStyleSheet(stylesheet(mode, sans, mono, tick_icon(mode).as_posix()))
        self.setFixedSize(760, 520)

        self.pages: dict[str, Page] = {
            "welcome": WelcomePage(),
            "check": CheckPage(run_checks),
            "setup": SetupPage(),
            "location": LocationPage(free_space),
            "folders": FoldersPage(known_folders),
            "install": install_page or PlaceholderPage("Installing Memex"),
            "finish": finish_page or PlaceholderPage("Memex is ready"),
        }
        self.stack = QStackedWidget()
        for key in PAGES:
            self.stack.addWidget(self.pages[key])
            self.pages[key].changed.connect(self.refresh)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._rail())
        main = QVBoxLayout()
        main.setContentsMargins(20, 18, 20, 16)
        main.addWidget(self.stack, 1)
        main.addLayout(self._footer())
        root.addLayout(main, 1)

        if isinstance(install_page, InstallPage):
            install_page.completed.connect(self._installed)
            install_page.cancelled.connect(self._cancelled)

        self._index = 0
        self.pages["welcome"].enter(state)
        self.refresh()

    def _installed(self, ctx) -> None:
        finish = self.pages["finish"]
        if isinstance(finish, FinishPage):
            finish.set_install(ctx.choices, ctx.system)
        self.show_page("finish")

    def _cancelled(self) -> None:
        self._closing = True
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt name)
        key = self.current_page()
        install = self.pages["install"]
        if key == "install" and isinstance(install, InstallPage) and not self._closing:
            event.ignore()               # the page asks, cancels, and closes us when it's undone
            install.request_cancel()
            return
        finish = self.pages["finish"]
        if key == "finish" and isinstance(finish, FinishPage):
            finish.finish()              # closing the last screen still makes the ticked shortcuts
        event.accept()

    # ── layout ───────────────────────────────────────────────────

    def _rail(self) -> QFrame:
        rail = QFrame()
        rail.setObjectName("rail")
        rail.setFixedWidth(132)
        column = QVBoxLayout(rail)
        column.setContentsMargins(0, 14, 0, 14)
        column.setSpacing(0)
        brand = QHBoxLayout()
        brand.setContentsMargins(14, 0, 14, 14)
        brand.setSpacing(8)
        logo = QLabel()
        if (ASSETS / "memex.png").is_file():
            logo.setPixmap(QPixmap(str(ASSETS / "memex.png")).scaled(
                22, 22, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        brand.addWidget(logo)
        name = QLabel("Memex")
        name.setObjectName("brand")
        brand.addWidget(name)
        brand.addStretch(1)
        column.addLayout(brand)
        self.rail_steps: list[QLabel] = []
        for text in RAIL_LABELS:
            step = QLabel(text)
            step.setObjectName("step")
            self.rail_steps.append(step)
            column.addWidget(step)
        column.addStretch(1)
        return rail

    def _footer(self) -> QVBoxLayout:
        column = QVBoxLayout()
        self.reason_label = QLabel()
        self.reason_label.setObjectName("reason")
        self.reason_label.setWordWrap(True)
        column.addWidget(self.reason_label)
        row = QHBoxLayout()
        row.addStretch(1)
        self.back_button = QPushButton("Back")
        self.cancel_button = QPushButton("Cancel")
        self.next_button = QPushButton("Next")
        self.next_button.setObjectName("primary")
        self.next_button.setDefault(True)
        self.back_button.clicked.connect(self.go_back)
        self.cancel_button.clicked.connect(self.close)
        self.next_button.clicked.connect(self.go_next)
        for button in (self.back_button, self.cancel_button, self.next_button):
            row.addWidget(button)
        column.addLayout(row)
        return column

    # ── navigation ───────────────────────────────────────────────

    def current_page(self) -> str:
        return PAGES[self._index]

    def page(self, key: str) -> Page:
        return self.pages[key]

    def _show(self, index: int) -> None:
        self._index = index
        page = self.pages[PAGES[index]]
        self.stack.setCurrentWidget(page)
        page.enter(self.state)
        self.refresh()

    def go_next(self) -> None:
        key = self.current_page()
        if page_blocks(key, self.state) is not None:
            return
        self.pages[key].apply(self.state)
        if key == "finish":
            self.close()
            return
        if key == "folders":
            if self.state.upgrade is not None and self._is_running():
                self.reason_label.setText("Close Memex first (its console window), then press Install: "
                                          "its files can't be updated while it runs.")
                return
            # Shortcuts are made on the Finish screen, where the person ticks them.
            choices = to_choices(self.state, desktop=False, menu=False, launch=False)
            self._show(self._index + 1)
            self._start_install(choices)
            return
        if key != "install":
            self._show(self._index + 1)

    def go_back(self) -> None:
        if 0 < self._index and self.current_page() not in ("install", "finish"):
            self._show(self._index - 1)

    def show_page(self, key: str) -> None:
        """Jump straight to a screen (for the install flow and the demo)."""
        self._show(PAGES.index(key))

    def refresh(self) -> None:
        key = self.current_page()
        reason = page_blocks(key, self.state)
        self.reason_label.setText(reason or "")
        self.next_button.setEnabled(reason is None)
        self.next_button.setText(next_label(key))
        self.next_button.setVisible(key != "install")
        self.back_button.setVisible(0 < self._index and key not in ("install", "finish"))
        self.cancel_button.setVisible(key not in ("install", "finish"))
        for i, step in enumerate(self.rail_steps):
            state = "done" if i < self._index else "on" if i == self._index else ""
            step.setProperty("state", state)
            step.setText(("✓ " if state == "done" else "") + RAIL_LABELS[i])
            repolish(step)


def demo(shots: str | None = None) -> None:
    """Open the window on this machine. With `shots`, save a picture of screens 1-5 there and quit."""
    from installer.choices import default_dirs
    app = QApplication.instance() or QApplication(sys.argv)
    system = platform.system()
    app_dir, data_dir = default_dirs(system)
    window = SetupWindow(WizardState(system=system, app_dir=app_dir, data_dir=data_dir))
    window.show()
    if not shots:
        app.exec()
        return
    out = Path(shots)
    out.mkdir(parents=True, exist_ok=True)
    for i, key in enumerate(PAGES[:5], start=1):
        if key != "welcome":
            window.show_page(key)
        if key == "check":
            while window.page("check").rows_shown() == 0:
                app.processEvents()
        app.processEvents()
        window.grab().save(str(out / f"{i}-{key}.png"))
    window.close()
