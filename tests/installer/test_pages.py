"""The setup window and screens 1-5."""
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from installer.choices import InstallChoices, InstallRecord  # noqa: E402
from installer.wizard import WizardState  # noqa: E402
from utils.system_check import TIERS, Check  # noqa: E402

OK = [Check("gpu", "GPU", "NVIDIA GeForce RTX 5070 Ti", "ok"),
      Check("gpu_memory", "GPU memory", "16 GB", "ok"),
      Check("ollama", "Ollama", "Not running", "warn", "Setup will install it")]


@pytest.fixture
def make_window(qtbot, tmp_path):
    from installer.ui.window import SetupWindow
    for name in ("Documents", "Desktop", "Downloads"):
        (tmp_path / name).mkdir()

    def make(checks=OK, mem=16303, free=500.0, upgrade=None, started=None):
        state = WizardState(system="Windows", app_dir=tmp_path / "Programs" / "Memex",
                            data_dir=tmp_path / "Memex" / "data", home=tmp_path,
                            ollama_models=tmp_path / ".ollama" / "models", upgrade=upgrade)
        w = SetupWindow(state, run_checks=lambda app_dir: (list(checks), mem),
                        start_install=(started.append if started is not None else lambda c: None),
                        free_space=lambda path: free, known_folders={}, is_running=lambda: False)
        qtbot.addWidget(w)
        w.show()
        return w
    return make


def _next(qtbot, w):
    qtbot.waitUntil(lambda: w.next_button.isEnabled(), timeout=3000)
    w.go_next()


def walk_to(qtbot, w, page):
    while w.current_page() != page:
        _next(qtbot, w)


def test_rail_marks_done_and_current_steps(qtbot, make_window):
    w = make_window()
    _next(qtbot, w)
    _next(qtbot, w)
    assert w.current_page() == "setup"
    states = [label.property("state") or "" for label in w.rail_steps]
    assert states[:4] == ["done", "done", "on", ""]
    assert w.rail_steps[0].text().startswith("✓")


def test_back_returns_to_the_previous_screen(qtbot, make_window):
    w = make_window()
    walk_to(qtbot, w, "setup")
    w.go_back()
    assert w.current_page() == "check"


def test_blocked_check_disables_next_and_shows_the_fix(qtbot, make_window):
    checks = OK + [Check("driver", "Driver", "531.00", "block", "Update your NVIDIA driver to 570 or newer.")]
    w = make_window(checks=checks)
    w.go_next()
    page = w.page("check")
    qtbot.waitUntil(lambda: page.rows_shown() == len(checks), timeout=3000)
    assert not w.next_button.isEnabled()
    assert "red" in w.reason_label.text()
    assert "Update your NVIDIA driver to 570 or newer." in page.visible_text()


def test_ollama_that_setup_will_install_is_marked_so(qtbot, make_window):
    w = make_window()
    w.go_next()
    page = w.page("check")
    qtbot.waitUntil(lambda: page.rows_shown() == len(OK), timeout=3000)
    assert "Will install" in page.visible_text()
    assert w.next_button.isEnabled()


def test_setup_preselects_the_recommended_tier_and_disables_too_big_ones(qtbot, make_window):
    w = make_window(mem=12282)
    walk_to(qtbot, w, "setup")
    cards = w.page("setup").cards
    assert cards["mid"].property("selected") is True
    assert "RECOMMENDED" in cards["mid"].text_shown()
    assert not cards["high"].isEnabled()
    assert cards["low"].isEnabled()
    qtbot.mouseClick(cards["low"], __import__("PySide6.QtCore", fromlist=["Qt"]).Qt.MouseButton.LeftButton)
    assert cards["low"].property("selected") is True and cards["mid"].property("selected") is False
    w.go_next()
    assert w.state.tier == TIERS[2]


def test_location_shows_space_and_blocks_when_short(qtbot, make_window):
    w = make_window(free=5.0)
    walk_to(qtbot, w, "location")
    assert not w.next_button.isEnabled()
    assert "space" in w.reason_label.text().lower()
    text = w.page("location").visible_text()
    assert "GB" in text and "5.0 GB free" in text


def test_location_paths_can_be_typed(qtbot, make_window, tmp_path):
    w = make_window()
    walk_to(qtbot, w, "location")
    page = w.page("location")
    page.data_edit.setText(str(tmp_path / "Programs" / "Memex" / "data"))
    assert not w.next_button.isEnabled() and "outside" in w.reason_label.text()
    page.data_edit.setText(str(tmp_path / "elsewhere"))
    assert w.next_button.isEnabled()
    w.go_next()
    assert w.state.data_dir == tmp_path / "elsewhere"


def test_update_says_the_index_is_kept(qtbot, make_window):
    w = make_window(upgrade=InstallRecord("0.1.0", "d", "high"))
    walk_to(qtbot, w, "location")
    assert "your index and settings are kept" in w.page("location").visible_text()


def test_folders_default_ticks_and_everything_option(qtbot, make_window):
    w = make_window()
    walk_to(qtbot, w, "folders")
    page = w.page("folders")
    assert {label: box.isChecked() for label, box in page.boxes.items()} == {
        "Documents": True, "Desktop": True, "Downloads": False}
    page.apply(w.state)
    assert w.state.folders == ["~/Documents", "~/Desktop"]
    page.everything.setChecked(True)
    assert not page.boxes["Documents"].isEnabled()
    page.apply(w.state)
    assert w.state.folders == ["~"]


def test_unticking_every_folder_blocks_install(qtbot, make_window):
    w = make_window()
    walk_to(qtbot, w, "folders")
    for box in w.page("folders").boxes.values():
        box.setChecked(False)
    assert not w.next_button.isEnabled()


def test_next_on_folders_reads_install_and_starts_it(qtbot, make_window, tmp_path):
    started = []
    w = make_window(started=started)
    walk_to(qtbot, w, "folders")
    assert w.next_button.text() == "Install"
    w.go_next()
    assert w.current_page() == "install"
    (choices,) = started
    assert isinstance(choices, InstallChoices)
    assert choices.tier == TIERS[0] and choices.folders == ["~/Documents", "~/Desktop"]
    assert choices.app_dir == tmp_path / "Programs" / "Memex"


# ── final-review fixes ───────────────────────────────────────────

def test_a_full_drive_is_a_note_on_the_check_page(qtbot, make_window):
    checks = OK + [Check("disk", "Disk space", "8 GB free", "block", "Free up space or choose another drive.")]
    w = make_window(checks=checks)
    w.go_next()
    page = w.page("check")
    qtbot.waitUntil(lambda: page.rows_shown() == len(checks), timeout=3000)
    assert w.next_button.isEnabled()
    assert "Location" in page.visible_text()


def test_an_update_shows_the_folders_already_chosen(qtbot, make_window, tmp_path):
    w = make_window(upgrade=InstallRecord("0.1.0", "d", "high"))
    w.state.folders = ["~/Desktop", str(tmp_path / "Notes")]
    walk_to(qtbot, w, "folders")
    page = w.page("folders")
    assert not page.boxes["Documents"].isChecked() and page.boxes["Desktop"].isChecked()
    assert page.boxes[str(tmp_path / "Notes")].isChecked()
    assert w.state.folders == ["~/Desktop", "~/Notes"]


def test_an_update_that_read_everything_still_does(qtbot, make_window):
    w = make_window(upgrade=InstallRecord("0.1.0", "d", "high"))
    w.state.folders = ["~"]
    walk_to(qtbot, w, "folders")
    assert w.page("folders").everything.isChecked() and w.state.folders == ["~"]


def test_an_update_waits_for_memex_to_close(qtbot, make_window):
    started = []
    w = make_window(upgrade=InstallRecord("0.1.0", "d", "high"), started=started)
    w._is_running = lambda: True
    walk_to(qtbot, w, "folders")
    w.go_next()
    assert w.current_page() == "folders" and started == []
    assert "Close Memex" in w.reason_label.text()


# ── found in the Part 3 frozen end-to-end ─────────────────────────

def test_an_added_folder_shows_its_path_once(qtbot, make_window, tmp_path, monkeypatch):
    from installer.ui import pages
    notes = tmp_path / "Notes"
    monkeypatch.setattr(pages.QFileDialog, "getExistingDirectory", lambda *a, **kw: str(notes))
    w = make_window()
    walk_to(qtbot, w, "folders")
    page = w.page("folders")
    page._add_folder()
    assert page.boxes[str(notes)].text() == str(notes)
