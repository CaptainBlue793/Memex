"""Screen order and what blocks Next."""
from pathlib import Path

import pytest

from installer import wizard as wz
from installer.choices import InstallRecord, space_by_drive, write_record
from utils.system_check import TIERS, Check

OK = [Check("gpu", "GPU", "RTX", "ok"), Check("ollama", "Ollama", "Running", "ok")]
HIGH, MID, LOW = TIERS


def _state(tmp_path, **kw):
    base = dict(system="Windows", checks=list(OK), gpu_memory_mb=16303, tier=HIGH,
                app_dir=tmp_path / "app", data_dir=tmp_path / "data",
                free_gb={}, folders=["~/Documents"], home=tmp_path,
                ollama_models=tmp_path / "ollama")
    base.update(kw)
    return wz.WizardState(**base)


def test_pages_and_rail_line_up():
    assert wz.PAGES == ("welcome", "check", "setup", "location", "folders", "install", "finish")
    assert len(wz.RAIL_LABELS) == len(wz.PAGES)


@pytest.mark.parametrize("page, change, words", [
    ("check", dict(checks=[]), "Checking"),
    ("check", dict(checks=[Check("driver", "Driver", "500", "block", "Update the driver")]), "red"),
    ("setup", dict(tier=None), "Choose"),
    ("setup", dict(tier=HIGH, gpu_memory_mb=12282), "memory"),
    ("location", dict(app_dir=None), "install"),
    ("location", dict(data_dir=None), "index"),
    ("location", dict(app_dir=Path("relative/app")), "full path"),
    ("folders", dict(folders=[]), "at least one"),
])
def test_each_blocking_rule(tmp_path, page, change, words):
    reason = wz.page_blocks(page, _state(tmp_path, **change))
    assert reason and words.lower() in reason.lower(), reason


@pytest.mark.parametrize("page", wz.PAGES)
def test_a_good_state_blocks_nothing(tmp_path, page):
    assert wz.page_blocks(page, _state(tmp_path)) is None


def test_ram_warning_does_not_block(tmp_path):
    checks = OK + [Check("ram", "RAM", "8 GB", "warn", "Close other apps")]
    assert wz.page_blocks("check", _state(tmp_path, checks=checks)) is None


def test_linux_needs_ollama_running_before_next(tmp_path):
    checks = [Check("gpu", "GPU", "RTX", "ok"), Check("ollama", "Ollama", "Not running", "warn", "x")]
    reason = wz.page_blocks("check", _state(tmp_path, system="Linux", checks=checks))
    assert "curl -fsSL https://ollama.com/install.sh | sh" in reason


def test_windows_lets_setup_install_ollama(tmp_path):
    checks = [Check("gpu", "GPU", "RTX", "ok"), Check("ollama", "Ollama", "Not running", "warn", "x")]
    assert wz.page_blocks("check", _state(tmp_path, checks=checks)) is None


def test_data_folder_inside_the_app_folder_is_refused(tmp_path):
    reason = wz.page_blocks("location", _state(tmp_path, data_dir=tmp_path / "app" / "data"))
    assert "outside" in reason
    reason = wz.page_blocks("location", _state(tmp_path, app_dir=tmp_path / "data" / "app"))
    assert "outside" in reason
    reason = wz.page_blocks("location", _state(tmp_path, data_dir=tmp_path / "app"))
    assert "outside" in reason


def test_a_full_folder_that_is_not_memex_is_refused_as_the_app_folder(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "thesis.docx").write_text("mine")
    assert "empty" in wz.page_blocks("location", _state(tmp_path))
    write_record(tmp_path / "app", InstallRecord("0.1.0", "d", "high"))
    assert wz.page_blocks("location", _state(tmp_path)) is None   # an earlier Memex: an update


def test_location_blocks_when_a_drive_is_short(tmp_path):
    state = _state(tmp_path)
    need = space_by_drive(wz.to_choices(state, desktop=True, menu=True, launch=True),
                          state.ollama_models)
    drive = next(iter(need))
    state.free_gb = {drive: 5.0}
    reason = wz.page_blocks("location", state)
    assert "space" in reason.lower() and "5.0 GB free" in reason
    state.free_gb = {drive: 500.0}
    assert wz.page_blocks("location", state) is None


def test_an_update_needs_less_room(tmp_path):
    state = _state(tmp_path, upgrade=InstallRecord("0.1.0", "d", "high"))
    drive = Path(Path(tmp_path).anchor)
    state.free_gb = {drive: 12.0}       # too little for a fresh install, enough for an update
    assert wz.page_blocks("location", state) is None
    state.upgrade = None
    assert "space" in wz.page_blocks("location", state).lower()


def test_folders_inside_memex_own_folders_are_refused(tmp_path):
    reason = wz.page_blocks("folders", _state(tmp_path, folders=[str(tmp_path / "data" / "notes")]))
    assert "never reads" in reason
    reason = wz.page_blocks("folders", _state(tmp_path, folders=["~/app"]))
    assert "never reads" in reason


def test_everything_in_the_profile_is_fine(tmp_path):
    assert wz.page_blocks("folders", _state(tmp_path, folders=["~"])) is None


def test_folders_page_label_is_install():
    assert wz.next_label("folders") == "Install"
    assert wz.next_label("finish") == "Finish"
    assert wz.next_label("check") == "Next"


def test_to_choices_carries_everything(tmp_path):
    c = wz.to_choices(_state(tmp_path), desktop=False, menu=True, launch=False)
    assert (c.tier, c.app_dir, c.data_dir, c.folders) == (HIGH, tmp_path / "app", tmp_path / "data",
                                                          ["~/Documents"])
    assert (c.desktop_shortcut, c.start_menu, c.launch_now) == (False, True, False)


# ── final-review fixes ───────────────────────────────────────────

def test_a_full_system_drive_does_not_block_the_check_page(tmp_path):
    checks = OK + [Check("disk", "Disk space", "8 GB free", "block", "Free up space or choose another drive.")]
    assert wz.page_blocks("check", _state(tmp_path, checks=checks)) is None


def test_a_folder_left_by_an_interrupted_install_can_be_reused(tmp_path):
    from installer.choices import INSTALLING_MARKER
    app = tmp_path / "app"
    app.mkdir()
    (app / "main.py").write_text("half")
    (app / INSTALLING_MARKER).write_text("")
    assert wz.page_blocks("location", _state(tmp_path)) is None
