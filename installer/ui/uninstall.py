"""The uninstaller window: what goes, what stays, and a choice about the index."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from installer import desktop
from installer.choices import read_record
from installer.ui.pages import _label
from installer.ui.theme import GradientTitle, load_fonts, stylesheet
from installer.ui.window import ASSETS, REPO_FONTS


class UninstallWindow(QWidget):
    def __init__(self, app_dir: Path, system: str, *,
                 uninstall: Callable[..., list[str]] = desktop.uninstall,
                 font_dir: Path | None = REPO_FONTS,
                 is_running: Callable[[], bool] = desktop.memex_running):
        super().__init__()
        self._is_running = is_running
        self.app_dir, self.system, self._uninstall = Path(app_dir), system, uninstall
        self.setObjectName("window")
        self.setWindowTitle("Uninstall Memex")
        if (ASSETS / "memex.ico").is_file():
            self.setWindowIcon(QIcon(str(ASSETS / "memex.ico")))
        sans, mono = load_fonts(font_dir)
        tick = ASSETS / "check.svg"
        self.setStyleSheet(stylesheet(sans, mono, tick.as_posix() if tick.is_file() else None))
        self.setMinimumWidth(560)

        column = QVBoxLayout(self)
        column.setContentsMargins(22, 20, 22, 16)
        column.setSpacing(6)
        column.addWidget(GradientTitle("Uninstall Memex"))
        record = read_record(self.app_dir)
        self.record = record

        if record is None:
            column.addWidget(_label(f"{self.app_dir} doesn't look like a Memex install "
                                    "(there's no install.json in it), so nothing will be removed.",
                                    "error", wrap=True))
        else:
            column.addWidget(_label("This removes:", "subtitle"))
            gone = [f"Memex and its models: {self.app_dir}"]
            gone += [f"Shortcut: {s}" for s in record.shortcuts]
            if system == "Windows":
                gone.append("The Memex entry in Installed apps")
            for line in gone:
                column.addWidget(_label(f"•  {line}", "muted", wrap=True))
            column.addSpacing(6)
            self.keep_box = QCheckBox(f"Keep your index and settings ({record.data_dir})")
            self.keep_box.setChecked(True)
            column.addWidget(self.keep_box)
            where = "Installed apps" if system == "Windows" else "your package manager or ollama.com"
            column.addWidget(_label("Ollama and its models stay: other apps may use them. To remove "
                                    f"them too, uninstall Ollama from {where}.", "faint", wrap=True))
        self.result = QVBoxLayout()
        column.addLayout(self.result)
        column.addStretch(1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.cancel_button = QPushButton("Cancel")
        self.uninstall_button = QPushButton("Uninstall")
        self.uninstall_button.setObjectName("primary")
        self.uninstall_button.setEnabled(record is not None)
        self.cancel_button.clicked.connect(self.close)
        self.uninstall_button.clicked.connect(self.run)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.uninstall_button)
        column.addLayout(buttons)

    def run(self) -> None:
        if self._is_running():
            self._say("Close Memex first (its console window), then press Uninstall again.", "error")
            return
        self.uninstall_button.setEnabled(False)
        try:
            removed = self._uninstall(self.app_dir, keep_data=self.keep_box.isChecked(), system=self.system)
        except (OSError, ValueError) as e:
            self._say(f"Uninstall stopped: {e}", "error")
            self.uninstall_button.setEnabled(True)
            return
        self.keep_box.setEnabled(False)
        self._say("Removed:", "subtitle")
        for line in removed:
            self._say(f"✓  {line}", "muted")
        self.cancel_button.setText("Close")

    def _say(self, text: str, name: str) -> None:
        label = _label(text, name, wrap=True)
        self.result.addWidget(label)
        label.show()

    def visible_text(self) -> str:
        parts = [w.text() for w in self.findChildren(QWidget)
                 if isinstance(w, (QLabel, QCheckBox, QPushButton)) and w.isVisibleTo(self)]
        return "\n".join(p for p in parts if p)
