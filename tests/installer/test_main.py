"""python -m installer: the setup window, the uninstaller, payload and upgrade detection."""
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402

from installer import __main__ as entry  # noqa: E402
from installer.choices import InstallRecord, write_record  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


class FakeWindow:
    made = []

    def __init__(self, *args, **kwargs):
        FakeWindow.made.append((type(self).__name__, args, kwargs))


class FakeSetup(FakeWindow):
    pass


class FakeUninstall(FakeWindow):
    pass


@pytest.fixture
def fakes(monkeypatch, tmp_path):
    FakeWindow.made = []
    monkeypatch.setattr(entry, "SetupWindow", FakeSetup)
    monkeypatch.setattr(entry, "UninstallWindow", FakeUninstall)
    monkeypatch.setattr(entry, "_run_app", lambda window: 0)
    monkeypatch.setattr(entry, "find_uv", lambda given: Path("uv.exe"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(entry, "registered_location", lambda: None)
    return FakeWindow.made


def test_uninstall_flag_opens_the_uninstaller(fakes, tmp_path, qapp):
    assert entry.main(["--uninstall", "--app-dir", str(tmp_path / "app")]) == 0
    ((kind, args, _),) = fakes
    assert kind == "FakeUninstall" and Path(args[0]) == tmp_path / "app"


def test_setup_opens_the_wizard(fakes, tmp_path, qapp):
    payload = tmp_path / "p.zip"
    payload.write_bytes(b"zip")
    assert entry.main(["--payload", str(payload)]) == 0
    ((kind, args, kwargs),) = fakes
    assert kind == "FakeSetup"
    assert kwargs["install_page"]._payload == payload


def test_missing_payload_is_built(monkeypatch, tmp_path):
    built = []
    monkeypatch.setattr(entry, "build_payload", lambda out: built.append(out) or out)
    missing = tmp_path / "build" / "memex-src.zip"
    monkeypatch.setattr(entry, "DEFAULT_PAYLOAD", missing)
    assert entry.find_payload(None) == missing
    assert built == [missing]
    given = tmp_path / "given.zip"
    given.write_bytes(b"z")
    assert entry.find_payload(str(given)) == given and built == [missing]


def test_existing_install_is_detected_as_an_upgrade(tmp_path, monkeypatch):
    monkeypatch.setattr(entry, "registered_location", lambda: None)
    env = {"LOCALAPPDATA": str(tmp_path / "local")}
    app = tmp_path / "local" / "Programs" / "Memex"
    app.mkdir(parents=True)
    write_record(app, InstallRecord("0.1.0", str(tmp_path / "my data"), "mid"))
    state = entry.build_state("Windows", env=env, home=tmp_path)
    assert state.upgrade is not None
    assert state.app_dir == app and state.data_dir == tmp_path / "my data"
    assert state.tier.key == "mid"


def test_an_install_found_through_the_registry_wins(tmp_path, monkeypatch):
    elsewhere = tmp_path / "D" / "Memex"
    elsewhere.mkdir(parents=True)
    write_record(elsewhere, InstallRecord("0.1.0", str(tmp_path / "D" / "data"), "high"))
    monkeypatch.setattr(entry, "registered_location", lambda: elsewhere)
    state = entry.build_state("Windows", env={"LOCALAPPDATA": str(tmp_path / "local")}, home=tmp_path)
    assert state.app_dir == elsewhere and state.upgrade is not None


def test_fresh_machine_gets_the_default_folders(tmp_path, monkeypatch):
    monkeypatch.setattr(entry, "registered_location", lambda: None)
    state = entry.build_state("Windows", env={"LOCALAPPDATA": str(tmp_path / "L")}, home=tmp_path)
    assert state.upgrade is None and state.tier is None
    assert state.app_dir == tmp_path / "L" / "Programs" / "Memex"


def test_missing_uv_is_explained(monkeypatch, qapp):
    shown = []
    monkeypatch.setattr(entry, "find_uv", lambda given: None)
    monkeypatch.setattr(entry, "_explain", lambda text: shown.append(text))
    assert entry.main([]) == 1
    assert "uv" in shown[0] and "docs.astral.sh/uv" in shown[0]


def test_main_runs_by_path_from_any_folder(tmp_path):
    out = subprocess.run([sys.executable, str(REPO / "installer" / "__main__.py"), "--help"],
                         cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert "--uninstall" in out.stdout


def _uninstall_window(qtbot, tmp_path, calls):
    from installer.ui.uninstall import UninstallWindow
    app = tmp_path / "app"
    app.mkdir()
    write_record(app, InstallRecord("0.1.0", str(tmp_path / "data"), "high",
                                    shortcuts=[str(tmp_path / "Memex.lnk")]))

    def fake_uninstall(app_dir, *, keep_data, system):
        calls.append(keep_data)
        return [f"Memex: {app_dir}"]
    w = UninstallWindow(app, "Windows", uninstall=fake_uninstall, is_running=lambda: False)
    qtbot.addWidget(w)
    w.show()
    return w


def test_uninstall_window_keeps_data_unless_unticked(qtbot, tmp_path):
    calls = []
    w = _uninstall_window(qtbot, tmp_path, calls)
    text = w.visible_text()
    assert str(tmp_path / "app") in text and "Memex.lnk" in text and "Ollama" in text
    assert w.keep_box.isChecked()
    qtbot.mouseClick(w.uninstall_button, Qt.MouseButton.LeftButton)
    assert calls == [True]
    assert f"Memex: {tmp_path / 'app'}" in w.visible_text()

    calls.clear()
    other = tmp_path / "two"
    other.mkdir()
    w2 = _uninstall_window(qtbot, other, calls)
    w2.keep_box.setChecked(False)
    qtbot.mouseClick(w2.uninstall_button, Qt.MouseButton.LeftButton)
    assert calls == [False]


def test_uninstall_window_reports_a_folder_that_is_not_memex(qtbot, tmp_path):
    from installer.ui.uninstall import UninstallWindow
    w = UninstallWindow(tmp_path, "Windows")
    qtbot.addWidget(w)
    w.show()
    assert not w.uninstall_button.isEnabled()
    assert "doesn't look like a Memex install" in w.visible_text()


def test_an_update_keeps_the_folders_memex_reads(tmp_path, monkeypatch):
    monkeypatch.setattr(entry, "registered_location", lambda: None)
    app = tmp_path / "local" / "Programs" / "Memex"
    app.mkdir(parents=True)
    data = tmp_path / "data"
    data.mkdir()
    (data / "settings.yaml").write_text('watch:\n  directories:\n    - "D:\\\\Notes"\n', encoding="utf-8")
    write_record(app, InstallRecord("0.1.0", str(data), "high"))
    state = entry.build_state("Windows", env={"LOCALAPPDATA": str(tmp_path / "local")}, home=tmp_path)
    assert state.folders == ["D:\\Notes"]


def test_uninstall_waits_for_memex_to_close(qtbot, tmp_path):
    from installer.ui.uninstall import UninstallWindow
    app = tmp_path / "app"
    app.mkdir()
    write_record(app, InstallRecord("0.1.0", str(tmp_path / "data"), "high"))
    calls = []
    w = UninstallWindow(app, "Windows", uninstall=lambda *a, **k: calls.append(1) or [],
                        is_running=lambda: True)
    qtbot.addWidget(w)
    w.show()
    w.run()
    assert calls == [] and "Close Memex" in w.visible_text()


def _frozen(monkeypatch, meipass):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)


def test_find_uv_prefers_bundled(monkeypatch, tmp_path):
    _frozen(monkeypatch, tmp_path)
    (tmp_path / "uv.exe").write_bytes(b"uv")
    monkeypatch.setattr(entry.shutil, "which", lambda name: str(tmp_path / "other" / "uv.exe"))
    assert entry.find_uv(None) == tmp_path / "uv.exe"


def test_find_uv_explicit_flag_still_wins(monkeypatch, tmp_path):
    _frozen(monkeypatch, tmp_path)
    (tmp_path / "uv.exe").write_bytes(b"uv")
    assert entry.find_uv("C:/tools/uv.exe") == Path("C:/tools/uv.exe")


def test_find_payload_uses_bundled_and_never_builds(monkeypatch, tmp_path):
    _frozen(monkeypatch, tmp_path)
    (tmp_path / "memex-src.zip").write_bytes(b"zip")

    def boom(out):
        raise AssertionError("must not build a payload when one is bundled")
    monkeypatch.setattr(entry, "build_payload", boom)
    assert entry.find_payload(None) == tmp_path / "memex-src.zip"


def test_frozen_uninstall_inside_app_dir_relaunches_from_a_copy(fakes, tmp_path, monkeypatch, qapp):
    app = tmp_path / "app"
    _frozen(monkeypatch, tmp_path / "meipass")
    monkeypatch.setattr(sys, "executable", str(app / "uninstall.exe"))
    seen = []
    monkeypatch.setattr(entry, "relaunch_outside",
                        lambda app_dir, exe, args, **kw: seen.append((app_dir, exe, args)) or True)
    assert entry.main(["--uninstall", "--app-dir", str(app)]) == 0
    assert fakes == []                                   # no window from the copy inside the folder
    assert seen == [(app, app / "uninstall.exe", ["--uninstall", "--app-dir", str(app)])]


def test_cleanup_copy_opens_the_window_then_deletes_itself(fakes, tmp_path, monkeypatch, qapp):
    app = tmp_path / "app"
    _frozen(monkeypatch, tmp_path / "meipass")
    copy = tmp_path / "temp" / "memex-uninstall-7.exe"
    monkeypatch.setattr(sys, "executable", str(copy))
    monkeypatch.setattr(entry, "relaunch_outside", lambda *a, **kw: pytest.fail("must not relaunch"))
    deleted = []
    monkeypatch.setattr(entry, "self_delete", deleted.append)
    assert entry.main(["--uninstall", "--app-dir", str(app), "--cleanup-self"]) == 0
    assert [kind for kind, _, _ in fakes] == ["FakeUninstall"]
    assert deleted == [copy]
