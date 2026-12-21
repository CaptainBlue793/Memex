"""Screens 6 and 7: installing, with pause / retry / cancel, then finish."""
import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QMessageBox  # noqa: E402

from installer.choices import InstallChoices, InstallRecord, read_record, write_record  # noqa: E402
from installer.runner import InstallResult  # noqa: E402
from utils.system_check import TIERS  # noqa: E402


class FakeInstall:
    """Stands in for runner.run_install; `script` decides what each call does."""

    def __init__(self, *script):
        self.script = list(script)
        self.calls = []

    def __call__(self, ctx, *, start_at=None):
        self.calls.append(start_at)
        return self.script.pop(0)(ctx)


def _wait_for_cancel(result):
    def run(ctx):
        ctx.reporter.step_started("llm")
        deadline = time.monotonic() + 5
        while not ctx.cancel.is_set() and time.monotonic() < deadline:
            time.sleep(0.01)
        if ctx.pause.is_set():
            return InstallResult("paused", "llm")
        return InstallResult(result, "llm")
    return run


@pytest.fixture
def choices(tmp_path):
    return InstallChoices(tier=TIERS[0], app_dir=tmp_path / "app", data_dir=tmp_path / "data",
                          folders=["~/Documents"])


@pytest.fixture
def make_page(qtbot):
    from installer.ui.progress import InstallPage

    def make(fake, rollback=lambda ctx: None):
        page = InstallPage(payload=Path("p.zip"), uv=Path("uv"), system="Windows",
                           run_install=fake, rollback=rollback)
        qtbot.addWidget(page)
        page.show()
        return page
    return make


def test_bars_follow_the_reporter(qtbot, make_page, choices):
    def script(ctx):
        ctx.reporter.step_started("python")
        ctx.reporter.step_finished("python")
        ctx.reporter.step_started("llm")
        ctx.reporter.progress("llm", 5, 10)
        return InstallResult("paused", "llm")
    page = make_page(FakeInstall(script))
    page.start(choices)
    qtbot.waitUntil(lambda: page.pause_button.text() == "Resume", timeout=3000)
    assert page.bars["llm"].value() == 50
    assert "5 / 10" in page.status["llm"].text()
    assert page.status["python"].text() == "Done"
    assert page.status["embedder"].text() == "Waiting"
    assert page.names["llm"].text() == "qwen3:14b"


def test_every_report_lands_in_the_install_log(qtbot, make_page, choices):
    def script(ctx):
        ctx.reporter.step_started("llm")
        ctx.reporter.detail("llm", "pulling manifest")
        return InstallResult("failed", "llm", "Couldn't download qwen3:14b: offline. Press Retry.")
    page = make_page(FakeInstall(script))
    page.start(choices)
    qtbot.waitUntil(lambda: page.retry_button.isVisible(), timeout=3000)
    log = (choices.data_dir / "install.log").read_text(encoding="utf-8")
    assert "llm" in log and "pulling manifest" in log and "offline" in log


def test_failure_offers_retry_from_the_failed_step(qtbot, make_page, choices):
    fake = FakeInstall(lambda ctx: InstallResult("failed", "embedder", "Couldn't download BAAI/bge-m3: "
                                                 "reset. Check your connection and press Retry."),
                       lambda ctx: InstallResult("done"))
    page = make_page(fake)
    page.start(choices)
    qtbot.waitUntil(lambda: page.retry_button.isVisible(), timeout=3000)
    assert "BAAI/bge-m3" in page.error_label.text()
    assert not page.pause_button.isVisible()
    with qtbot.waitSignal(page.completed, timeout=3000):
        qtbot.mouseClick(page.retry_button, Qt.MouseButton.LeftButton)
    assert fake.calls == [None, "embedder"]


def test_pause_then_resume(qtbot, make_page, choices):
    fake = FakeInstall(_wait_for_cancel("cancelled"), lambda ctx: InstallResult("done"))
    page = make_page(fake)
    page.start(choices)
    qtbot.waitUntil(lambda: page.running(), timeout=3000)
    qtbot.mouseClick(page.pause_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: page.pause_button.text() == "Resume", timeout=3000)
    with qtbot.waitSignal(page.completed, timeout=3000):
        qtbot.mouseClick(page.pause_button, Qt.MouseButton.LeftButton)
    assert fake.calls == [None, "llm"]


def test_cancel_asks_first(qtbot, make_page, choices, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)
    page = make_page(FakeInstall(_wait_for_cancel("cancelled")))
    page.start(choices)
    qtbot.waitUntil(lambda: page.running(), timeout=3000)
    qtbot.mouseClick(page.cancel_button, Qt.MouseButton.LeftButton)
    assert not page.context.cancel.is_set()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    with qtbot.waitSignal(page.cancelled, timeout=3000):
        qtbot.mouseClick(page.cancel_button, Qt.MouseButton.LeftButton)


def test_cancel_after_a_failure_rolls_back(qtbot, make_page, choices, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    rolled = []
    page = make_page(FakeInstall(lambda ctx: InstallResult("failed", "llm", "no")), rollback=rolled.append)
    page.start(choices)
    qtbot.waitUntil(lambda: page.retry_button.isVisible(), timeout=3000)
    with qtbot.waitSignal(page.cancelled, timeout=3000):
        qtbot.mouseClick(page.cancel_button, Qt.MouseButton.LeftButton)
    assert rolled == [page.context]


@pytest.fixture
def make_finish(qtbot, choices):
    from installer.ui.progress import FinishPage

    def make():
        made, launched = [], []
        page = FinishPage(make_shortcuts=lambda system, app, launcher, desktop, menu:
                          made.append((desktop, menu)) or [app / "Memex.lnk"],
                          launch=launched.append)
        qtbot.addWidget(page)
        choices.app_dir.mkdir(parents=True)
        write_record(choices.app_dir, InstallRecord("0.1.0", str(choices.data_dir), "high"))
        page.set_install(choices, "Windows")
        page.show()
        return page, made, launched
    return make


def test_finish_makes_the_ticked_shortcuts_and_launches(make_finish, choices):
    page, made, launched = make_finish()
    assert "qwen3:14b" in page.visible_text()
    page.desktop_box.setChecked(False)
    page.finish()
    page.finish()                                     # a second press does nothing more
    assert made == [(False, True)]
    assert launched == [choices.app_dir / "launch.cmd"]
    assert read_record(choices.app_dir).shortcuts == [str(choices.app_dir / "Memex.lnk")]


def test_finish_without_launch(make_finish):
    page, made, launched = make_finish()
    page.launch_box.setChecked(False)
    page.finish()
    assert launched == []


def _window(qtbot, tmp_path, fake, monkeypatch=None):
    from installer.ui.progress import FinishPage, InstallPage
    from installer.ui.window import SetupWindow
    from installer.wizard import WizardState
    from utils.system_check import Check
    (tmp_path / "Documents").mkdir(exist_ok=True)
    made = []
    install = InstallPage(payload=Path("p.zip"), uv=Path("uv"), system="Windows",
                          run_install=fake, rollback=lambda ctx: None)
    finish = FinishPage(make_shortcuts=lambda *a, **k: made.append(a) or [], launch=lambda p: None)
    state = WizardState(system="Windows", app_dir=tmp_path / "app", data_dir=tmp_path / "data",
                        home=tmp_path, ollama_models=tmp_path / "o")
    w = SetupWindow(state, run_checks=lambda d: ([Check("gpu", "GPU", "x", "ok")], 16303),
                    free_space=lambda p: 500.0, known_folders={}, install_page=install,
                    finish_page=finish, is_running=lambda: False)
    qtbot.addWidget(w)
    w.show()
    while w.current_page() != "install":
        qtbot.waitUntil(lambda: w.next_button.isEnabled(), timeout=3000)
        w.go_next()
    return w, made


def test_done_moves_to_finish(qtbot, tmp_path):
    def done(ctx):
        ctx.choices.app_dir.mkdir(parents=True, exist_ok=True)
        write_record(ctx.choices.app_dir, InstallRecord("0.1.0", "d", "high"))
        return InstallResult("done")
    w, made = _window(qtbot, tmp_path, FakeInstall(done))
    qtbot.waitUntil(lambda: w.current_page() == "finish", timeout=3000)
    assert w.next_button.text() == "Finish" and not w.back_button.isVisible()
    w.close()                                         # closing on Finish still makes the shortcuts
    assert len(made) == 1


def test_closing_during_install_asks_then_cancels(qtbot, tmp_path, monkeypatch):
    w, _ = _window(qtbot, tmp_path, FakeInstall(_wait_for_cancel("cancelled")))
    page = w.page("install")
    qtbot.waitUntil(lambda: page.running(), timeout=3000)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)
    w.close()
    assert w.isVisible() and not page.context.cancel.is_set()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    w.close()
    qtbot.waitUntil(lambda: not w.isVisible(), timeout=3000)
    assert page.context.cancel.is_set()


def test_a_resumed_download_does_not_count_as_speed(qtbot, make_page, choices):
    def script(ctx):
        r = ctx.reporter
        r.step_started("llm")
        r.progress("llm", 9_300_000_000, 9_300_000_000)
        r.step_finished("llm")
        r.step_started("embedder")
        time.sleep(0.2)
        r.progress("embedder", 2_000_000_000, 2_300_000_000)   # already on disk from an earlier try
        time.sleep(1.2)
        r.progress("embedder", 2_012_000_000, 2_300_000_000)   # 12 MB in 1.2 s
        return InstallResult("paused", "embedder")
    page = make_page(FakeInstall(script))
    page.start(choices)
    qtbot.waitUntil(lambda: page.pause_button.text() == "Resume", timeout=5000)
    line = page.subtitle_label.text()
    speed = int(line.split(" MB/s")[0].rsplit(" ", 1)[-1])
    assert 5 <= speed <= 15, line


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="Windows only")
def test_launch_uses_startfile_on_windows(monkeypatch):
    import os
    import subprocess

    from installer.ui import progress
    opened = []
    monkeypatch.setattr(os, "startfile", opened.append)
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: pytest.fail("no cmd /c"))
    launcher = Path("C:/x (y) & z/launch.cmd")
    progress._launch_detached(launcher)
    assert opened == [str(launcher)]
