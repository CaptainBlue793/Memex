"""Screens 6 and 7: the install itself (bars, pause, retry, cancel) and the finish screen."""
from __future__ import annotations

import os
import subprocess
import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QMessageBox, QProgressBar,
                               QPushButton, QVBoxLayout)

from installer import desktop, runner
from installer.choices import SIZES_GB, InstallChoices, read_record, write_record
from installer.runner import BAR_STEPS, STEP_LABELS, Context, InstallResult
from installer.ui.pages import Page, _label
from installer.wizard import WizardState

BYTE_STEPS = ("llm", "embedder", "reranker")
LOG_NAME = "install.log"


def format_bytes(done: int, total: int) -> str:
    for size, unit in ((1e9, "GB"), (1e6, "MB")):
        if total >= size:
            return f"{done / size:.1f} / {total / size:.1f} {unit}"
    return f"{done} / {total} B"


class InstallWorker(QObject):
    """The Reporter the install engine talks to. Its calls arrive on the install thread and
    are passed to the page as queued signals; each is also written to install.log."""

    sig_started = Signal(str)
    sig_progress = Signal(str, object, object)     # bytes overflow a 32-bit Qt int
    sig_detail = Signal(str, str)
    sig_finished = Signal(str)
    done = Signal(object)                          # InstallResult

    def __init__(self):
        super().__init__()
        self.log_path: Path | None = None
        self._lock = threading.Lock()
        self._logged_tenth: dict[str, int] = {}

    def log(self, text: str) -> None:
        if self.log_path is None:
            return
        line = f"{datetime.now().isoformat(timespec='seconds')}  {text}\n"
        with self._lock:
            try:
                with open(self.log_path, "a", encoding="utf-8") as f:
                    f.write(line)
            except OSError:
                pass

    # Reporter
    def step_started(self, key: str) -> None:
        self.log(f"[{key}] started")
        self.sig_started.emit(key)

    def progress(self, key: str, done: int, total: int) -> None:
        if total:
            tenth = int(done * 10 / total)
            if self._logged_tenth.get(key) != tenth:
                self._logged_tenth[key] = tenth
                self.log(f"[{key}] {format_bytes(done, total)}")
        self.sig_progress.emit(key, done, total)

    def detail(self, key: str, text: str) -> None:
        self.log(f"[{key}] {text}")
        self.sig_detail.emit(key, text)

    def step_finished(self, key: str) -> None:
        self.log(f"[{key}] done")
        self.sig_finished.emit(key)


class InstallPage(Page):
    title = "Installing Memex"
    subtitle = "This takes a while. You can pause and carry on later."

    completed = Signal(object)     # the Context, when every step is done
    cancelled = Signal()           # after the person cancelled and the rollback ran

    def __init__(self, *, payload: Path, uv: Path, system: str,
                 run_install: Callable[..., InstallResult] = runner.run_install,
                 rollback: Callable[[Context], None] = runner.rollback, parent=None):
        super().__init__(parent)
        self._payload, self._uv, self._system = Path(payload), Path(uv), system
        self._run_install, self._rollback = run_install, rollback
        self.context: Context | None = None
        self.worker = InstallWorker()
        self.worker.sig_started.connect(self._started)
        self.worker.sig_progress.connect(self._progress)
        self.worker.sig_detail.connect(self._detail)
        self.worker.sig_finished.connect(self._finished)
        self.worker.done.connect(self._done)
        self._running = False
        self._resume_at: str | None = None
        self._cancel_requested = False
        self._bytes: dict[str, tuple[int, int]] = {}
        self._finished_steps: set[str] = set()
        self._samples: deque[tuple[float, int]] = deque()

        self.names: dict[str, QLabel] = {}
        self.status: dict[str, QLabel] = {}
        self.bars: dict[str, QProgressBar] = {}
        for key in BAR_STEPS:
            row = QHBoxLayout()
            self.names[key] = _label(STEP_LABELS[key])
            self.status[key] = _label("Waiting", "muted")
            row.addWidget(self.names[key])
            row.addStretch(1)
            row.addWidget(self.status[key])
            self.body.addLayout(row)
            bar = QProgressBar()
            bar.setTextVisible(False)
            bar.setRange(0, 100)
            bar.setValue(0)
            self.bars[key] = bar
            self.body.addWidget(bar)
            self.body.addSpacing(4)
        self.detail_label = _label("", "faint")
        self.body.addWidget(self.detail_label)
        self.error_label = _label("", "error", wrap=True)
        self.error_label.hide()
        self.body.addWidget(self.error_label)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.log_button = QPushButton("Show log")
        self.retry_button = QPushButton("Retry")
        self.retry_button.setObjectName("primary")
        self.pause_button = QPushButton("Pause")
        self.cancel_button = QPushButton("Cancel")
        for button in (self.log_button, self.retry_button, self.pause_button, self.cancel_button):
            buttons.addWidget(button)
        self.log_button.hide()
        self.retry_button.hide()
        self.log_button.clicked.connect(self._show_log)
        self.retry_button.clicked.connect(self._retry)
        self.pause_button.clicked.connect(self._pause_or_resume)
        self.cancel_button.clicked.connect(self.request_cancel)
        self.body.addSpacing(8)
        self.body.addLayout(buttons)

    # ── running ──────────────────────────────────────────────────

    def running(self) -> bool:
        return self._running

    def start(self, choices: InstallChoices) -> None:
        names = {"llm": choices.tier.llm, "embedder": "bge-m3 (search)",
                 "reranker": "bge-reranker (search)"}
        for key, text in names.items():
            self.names[key].setText(text)
        data = Path(choices.data_dir)
        try:
            data.mkdir(parents=True, exist_ok=True)
            self.worker.log_path = data / LOG_NAME
        except OSError:
            self.worker.log_path = None
        self.worker.log(f"Installing Memex into {choices.app_dir} (data: {data}, model: {choices.tier.llm})")
        self.context = Context(choices=choices, payload=self._payload, uv=self._uv,
                               system=self._system, reporter=self.worker)
        self._run(None)

    def _run(self, start_at: str | None) -> None:
        ctx = self.context
        assert ctx is not None
        self._running = True
        self.error_label.hide()
        self.retry_button.hide()
        self.log_button.hide()
        self.pause_button.show()
        self.pause_button.setEnabled(True)
        self.pause_button.setText("Pause")
        run_install, worker = self._run_install, self.worker

        def work():
            try:
                result = run_install(ctx, start_at=start_at)
            except Exception as e:  # noqa: BLE001 — shown with Retry like any failure
                result = InstallResult("failed", start_at or "unpack",
                                       f"Setup stopped unexpectedly: {e}. Press Retry.")
            worker.done.emit(result)

        threading.Thread(target=work, daemon=True).start()

    def _fresh_events(self) -> None:
        assert self.context is not None
        self.context.cancel = threading.Event()
        self.context.pause = threading.Event()

    def _done(self, result: InstallResult) -> None:
        self._running = False
        self.worker.log(f"result: {result.status} {result.step or ''} {result.message}".rstrip())
        if self._cancel_requested and result.status in ("paused", "failed"):
            self._rollback(self.context)
            result = InstallResult("cancelled", result.step)
        if result.status == "done":
            self.pause_button.hide()
            self.cancel_button.hide()
            self.completed.emit(self.context)
        elif result.status == "cancelled":
            self.cancelled.emit()
        elif result.status == "paused":
            self._resume_at = result.step
            self.pause_button.setText("Resume")
            self.pause_button.setEnabled(True)
            self.detail_label.setText("Paused. Downloads carry on from where they stopped.")
        else:
            self._resume_at = result.step
            self.pause_button.hide()
            self.error_label.setText(result.message or "Something went wrong. Press Retry.")
            self.error_label.show()
            self.retry_button.show()
            self.log_button.setVisible(self.worker.log_path is not None)

    def _pause_or_resume(self) -> None:
        if self.context is None:
            return
        if self._running:
            self.context.pause.set()
            self.context.cancel.set()
            self.pause_button.setEnabled(False)
            self.pause_button.setText("Pausing…")
        else:
            self._fresh_events()
            self._run(self._resume_at)

    def _retry(self) -> None:
        self._fresh_events()
        self._run(self._resume_at)

    def request_cancel(self) -> bool:
        """Ask first; then stop and undo a fresh install. Returns whether the person said yes."""
        answer = QMessageBox.question(
            self, "Cancel the install?",
            "Stop installing Memex? A new install is removed again; an existing one is kept as it was.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return False
        if self.context is None:
            self.cancelled.emit()
            return True
        if self._running:
            self._cancel_requested = True
            self.context.pause.clear()
            self.context.cancel.set()
            self.pause_button.setEnabled(False)
            self.cancel_button.setEnabled(False)
            self.detail_label.setText("Stopping…")
        else:
            self._rollback(self.context)
            self.worker.log("cancelled")
            self.cancelled.emit()
        return True

    def _show_log(self) -> None:
        if self.worker.log_path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.worker.log_path)))

    # ── what the bars show ───────────────────────────────────────

    def _started(self, key: str) -> None:
        if key in self.status:
            self.status[key].setText("Working…")
        self.detail_label.setText(f"{STEP_LABELS.get(key, key)}…")

    def _progress(self, key: str, done: int, total: int) -> None:
        if key not in self.bars:
            return
        bar = self.bars[key]
        if total <= 0:
            bar.setRange(0, 0)
            self.status[key].setText("Working…")
        else:
            bar.setRange(0, 100)
            bar.setValue(min(100, int(done * 100 / total)))
            self.status[key].setText(format_bytes(done, total))
        if key in BYTE_STEPS and total > 0:
            first = key not in self._bytes
            self._bytes[key] = (done, total)
            if first:
                # A resumed download starts with what's already on disk: that isn't speed.
                self._samples.clear()
            self._overall()

    def _detail(self, key: str, text: str) -> None:
        text = text if len(text) <= 110 else text[:107] + "…"
        self.detail_label.setText(text)

    def _finished(self, key: str) -> None:
        self._finished_steps.add(key)
        if key in self.bars:
            self.bars[key].setRange(0, 100)
            self.bars[key].setValue(100)
            self.status[key].setText("Done")
        if key in BYTE_STEPS:
            self._overall()

    def _overall(self) -> None:
        assert self.context is not None
        expected = {"llm": SIZES_GB.get(self.context.choices.tier.llm, 0.0),
                    "embedder": SIZES_GB["embedder"], "reranker": SIZES_GB["reranker"]}
        done = total = 0
        for key in BYTE_STEPS:
            got_done, got_total = self._bytes.get(key, (0, int(expected[key] * 1e9)))
            total += got_total
            done += got_total if key in self._finished_steps else got_done
        now = time.monotonic()
        self._samples.append((now, done))
        while self._samples and now - self._samples[0][0] > 10:
            self._samples.popleft()
        line = f"{done / 1e9:.1f} of {total / 1e9:.1f} GB"
        first_t, first_done = self._samples[0]
        if now - first_t >= 1 and done > first_done:
            speed = (done - first_done) / (now - first_t)
            left = (total - done) / speed
            when = "under a minute" if left < 60 else f"about {round(left / 60)} min"
            line += f" · {speed / 1e6:.0f} MB/s · {when} left"
        self.subtitle_label.setText(line)


def _launch_detached(launcher: Path) -> None:
    if launcher.suffix == ".cmd":
        # startfile, not "cmd /c": cmd re-parses the path and breaks on ( ) & ^ @.
        # launch.cmd cds to its own folder (%~dp0), so no working folder is needed.
        os.startfile(str(launcher))
    else:
        subprocess.Popen([str(launcher)], cwd=str(launcher.parent), start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class FinishPage(Page):
    title = "Memex is ready"
    subtitle = "It opens in your browser and starts reading the folders you chose."

    def __init__(self, *, make_shortcuts=desktop.create_shortcuts,
                 launch: Callable[[Path], None] = _launch_detached, parent=None):
        super().__init__(parent)
        self._make_shortcuts, self._launch = make_shortcuts, launch
        self._choices: InstallChoices | None = None
        self._system = ""
        self._finished = False
        self.desktop_box = QCheckBox("Create a desktop shortcut")
        self.menu_box = QCheckBox("Add to the Start menu")
        self.launch_box = QCheckBox("Launch Memex now")
        for box in (self.desktop_box, self.menu_box, self.launch_box):
            box.setChecked(True)
            self.body.addWidget(box)
        self.body.addSpacing(8)
        row = QHBoxLayout()
        row.addWidget(_label("Answer model", "rowKey"))
        row.addStretch(1)
        self.model_label = _label("", "mono")
        row.addWidget(self.model_label)
        self.body.addLayout(row)
        self.error_label = _label("", "error", wrap=True)
        self.error_label.hide()
        self.body.addWidget(self.error_label)

    def set_install(self, choices: InstallChoices, system: str) -> None:
        self._choices, self._system = choices, system
        self.model_label.setText(choices.tier.llm)
        self.menu_box.setText("Add to the Start menu" if system == "Windows"
                              else "Add to the applications menu")

    def launcher(self) -> Path:
        assert self._choices is not None
        name = "launch.cmd" if self._system == "Windows" else "launch.sh"
        return Path(self._choices.app_dir) / name

    def apply(self, state: WizardState) -> None:
        self.finish()

    def finish(self) -> None:
        """Make the ticked shortcuts and start Memex if asked. Runs once."""
        if self._finished or self._choices is None:
            return
        self._finished = True
        app = Path(self._choices.app_dir)
        launcher = self.launcher()
        try:
            made = self._make_shortcuts(self._system, app, launcher,
                                        desktop=self.desktop_box.isChecked(),
                                        menu=self.menu_box.isChecked()) or []
            record = read_record(app)
            if record is not None:
                record.shortcuts = sorted(set(record.shortcuts) | {str(p) for p in made})
                write_record(app, record)
        except OSError as e:
            self.error_label.setText(f"Couldn't make the shortcuts: {e}")
            self.error_label.show()
        if self.launch_box.isChecked():
            self._launch(launcher)
