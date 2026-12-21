"""Launchers, shortcuts, Windows registration and uninstall."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from installer import desktop
from installer.choices import InstallRecord, read_record, write_record

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
TEST_KEY = r"Software\MemexTest\Uninstall\Memex"


def test_launchers_quote_paths_with_spaces(tmp_path):
    app = tmp_path / "Zoë Smith" / "Memex App"
    data = tmp_path / "Zoë Smith" / "My Data 100%"
    win = desktop.launcher_text("Windows", app, data)
    assert win.count(f'"MEMEX_HOME={str(data).replace("%", "%%")}"') == 1
    assert 'cd /d "%~dp0"' in win
    assert "chcp 65001" in win                     # non-ASCII paths survive cmd.exe

    quirky = Path("/home/zoë/it's mine/data")
    lin = desktop.launcher_text("Linux", Path("/opt/memex app"), quirky)
    assert lin.startswith("#!/bin/sh\n")
    assert "MEMEX_HOME='/home/zoë/it'\\''s mine/data'" in lin
    assert lin.count("MEMEX_HOME=") == 1


@windows_only
def test_windows_launcher_starts_memex(tmp_path):
    app = tmp_path / "Zoë Smith" / "Memex App"
    data = tmp_path / "Zoë Smith" / "My Data"
    (app / ".venv" / "Scripts").mkdir(parents=True)
    # A venv's python.exe is a small launcher that must sit beside pyvenv.cfg;
    # pointing at the running interpreter works the same for this test.
    shutil.copy(sys.executable, app / ".venv" / "Scripts" / "python.exe")
    for dll in Path(sys.executable).parent.glob("*.dll"):
        shutil.copy(dll, app / ".venv" / "Scripts")
    cfg = Path(sys.executable).parent.parent / "pyvenv.cfg"
    if cfg.exists():
        shutil.copy(cfg, app / ".venv" / "pyvenv.cfg")
    out = tmp_path / "seen.txt"
    (app / "main.py").write_text(
        "import os, pathlib\n"
        f"pathlib.Path(r'{out}').write_text(os.environ['MEMEX_HOME'] + '|' + os.environ['HF_HOME'] "
        "+ '|' + os.getcwd(), encoding='utf-8')\n", encoding="utf-8")
    launcher = desktop.write_launcher("Windows", app, data)
    subprocess.run(["cmd", "/c", str(launcher)], check=True, timeout=60,
                   stdin=subprocess.DEVNULL, capture_output=True)
    memex_home, hf_home, cwd = out.read_text(encoding="utf-8").split("|")
    assert Path(memex_home) == data
    assert Path(hf_home) == app / "models"
    assert Path(cwd) == app


def test_uninstall_command_from_source_runs_without_the_repo_as_cwd(tmp_path):
    cmd = desktop.uninstall_command(tmp_path / "app")
    assert cmd[-3:] == ["--uninstall", "--app-dir", str(tmp_path / "app")]
    assert Path(cmd[1]).name == "__main__.py"   # Task 11 checks it runs by path


@windows_only
def test_registration_round_trip():
    import winreg
    app = Path(r"C:\Program Files Test\Memex")
    try:
        desktop.register_windows(app, "0.1.0", key=TEST_KEY, size_kb=1234)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, TEST_KEY) as k:
            assert winreg.QueryValueEx(k, "DisplayName")[0] == "Memex"
            assert winreg.QueryValueEx(k, "DisplayVersion")[0] == "0.1.0"
            assert winreg.QueryValueEx(k, "InstallLocation")[0] == str(app)
            assert winreg.QueryValueEx(k, "NoModify")[0] == 1
            assert winreg.QueryValueEx(k, "EstimatedSize")[0] == 1234
            assert f'"{app}"' in winreg.QueryValueEx(k, "UninstallString")[0]
        desktop.unregister_windows(key=TEST_KEY)
        with pytest.raises(FileNotFoundError):
            winreg.OpenKey(winreg.HKEY_CURRENT_USER, TEST_KEY)
    finally:
        for k in (TEST_KEY, r"Software\MemexTest\Uninstall", r"Software\MemexTest"):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, k)
            except OSError:
                pass


def _installed(tmp_path, data_name="data"):
    app, data = tmp_path / "app", tmp_path / data_name
    (app / ".venv").mkdir(parents=True)
    (app / "main.py").write_text("x")
    (data / "chroma").mkdir(parents=True)
    (data / ".env").write_text("A=1")
    (data / "manifest.db").write_text("db")
    shortcut = tmp_path / "Desktop" / "Memex.lnk"
    shortcut.parent.mkdir()
    shortcut.write_text("lnk")
    write_record(app, InstallRecord("0.1.0", str(data), "high", ["main.py"], "now",
                                    shortcuts=[str(shortcut)]))
    return app, data, shortcut


def test_uninstall_keeps_data_by_default(tmp_path):
    app, data, shortcut = _installed(tmp_path)
    removed = desktop.uninstall(app, keep_data=True, system="Linux")
    assert not app.exists() and not shortcut.exists()
    assert (data / ".env").exists()
    assert any(str(app) in line for line in removed)


def test_uninstall_can_remove_data(tmp_path):
    app, data, _ = _installed(tmp_path)
    removed = desktop.uninstall(app, keep_data=False, system="Linux")
    assert not app.exists() and not data.exists()
    assert any(str(data) in line for line in removed)


def test_removing_data_never_takes_the_persons_own_files(tmp_path):
    app, data, _ = _installed(tmp_path, data_name="Documents")
    (data / "thesis.docx").write_text("years of work")
    desktop.uninstall(app, keep_data=False, system="Linux")
    assert (data / "thesis.docx").read_text() == "years of work"
    assert not (data / ".env").exists() and not (data / "chroma").exists()


def test_uninstall_refuses_a_folder_that_is_not_a_memex_install(tmp_path):
    (tmp_path / "precious.txt").write_text("keep")
    with pytest.raises(ValueError):
        desktop.uninstall(tmp_path, keep_data=False, system="Linux")
    assert (tmp_path / "precious.txt").exists()


def test_linux_desktop_entry(tmp_path):
    app = tmp_path / "memex app"
    launcher = app / "launch.sh"
    made = desktop.create_shortcuts("Linux", app, launcher, desktop=False, menu=True,
                                    env={"HOME": str(tmp_path)})
    entry = tmp_path / ".local" / "share" / "applications" / "memex.desktop"
    assert made == [entry]
    text = entry.read_text(encoding="utf-8")
    assert f'Exec="{launcher.as_posix()}"' in text
    assert f"Icon={(app / 'installer-assets' / 'memex.png').as_posix()}" in text


def test_linux_desktop_copy_goes_to_the_desktop_folder(tmp_path):
    (tmp_path / "Desktop").mkdir()
    app = tmp_path / "app"
    made = desktop.create_shortcuts("Linux", app, app / "launch.sh", desktop=True, menu=False,
                                    env={"HOME": str(tmp_path)})
    assert made == [tmp_path / "Desktop" / "memex.desktop"]


@windows_only
def test_windows_shortcuts_with_awkward_paths(tmp_path):
    app = tmp_path / "Zoë's App"
    app.mkdir()
    launcher = desktop.write_launcher("Windows", app, tmp_path / "data")
    made = desktop.create_shortcuts("Windows", app, launcher, desktop=True, menu=True,
                                    desktop_dir=tmp_path / "Desk", menu_dir=tmp_path / "Menu")
    assert sorted(made) == sorted([tmp_path / "Desk" / "Memex.lnk", tmp_path / "Menu" / "Memex.lnk"])
    assert all(p.is_file() for p in made)


def test_uninstall_keeps_the_entry_when_the_folder_is_locked(tmp_path, monkeypatch):
    app, data, shortcut = _installed(tmp_path)

    def locked(path, attempts=5):
        raise PermissionError("main.py is in use")
    monkeypatch.setattr(desktop, "_rmtree", locked)
    with pytest.raises(PermissionError):
        desktop.uninstall(app, keep_data=True, system="Linux")
    assert shortcut.exists()             # still there, so the person can try again


def test_memex_running_checks_its_port():
    import socket
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()
    try:
        assert desktop.memex_running(port=server.getsockname()[1])
    finally:
        server.close()
    assert not desktop.memex_running(port=9)


# ── the frozen uninstaller (Part 3) ──────────────────────────────

def test_uninstall_command_when_frozen_points_into_app_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    app = tmp_path / "app"
    assert desktop.uninstall_command(app) == [str(app / "uninstall.exe"), "--uninstall",
                                              "--app-dir", str(app)]


def test_copy_uninstaller_replaces_older_copy(tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    (app / desktop.UNINSTALLER).write_bytes(b"old")
    exe = tmp_path / "MemexSetup.exe"
    exe.write_bytes(b"new")
    assert desktop.copy_uninstaller(app, exe) == app / "uninstall.exe"
    assert (app / "uninstall.exe").read_bytes() == b"new"


def test_copy_uninstaller_from_itself_is_a_no_op(tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    (app / desktop.UNINSTALLER).write_bytes(b"same")
    assert desktop.copy_uninstaller(app, app / "uninstall.exe") == app / "uninstall.exe"
    assert (app / "uninstall.exe").read_bytes() == b"same"


class FakePopen:
    def __init__(self):
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))


def test_relaunch_outside_copies_and_starts_from_temp(tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    exe = app / "uninstall.exe"
    exe.write_bytes(b"exe")
    temp = tmp_path / "Ana María temp"
    temp.mkdir()
    popen = FakePopen()
    args = ["--uninstall", "--app-dir", str(app)]
    assert desktop.relaunch_outside(app, exe, args, temp_dir=temp, popen=popen) is True
    ((argv, _),) = popen.calls
    copy = Path(argv[0])
    assert copy.parent == temp and copy.name.startswith("memex-uninstall-") and copy.suffix == ".exe"
    assert copy.read_bytes() == b"exe"
    assert argv[1:] == args + ["--cleanup-self"]


def test_relaunch_outside_does_nothing_when_already_outside(tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    exe = tmp_path / "Downloads" / "MemexSetup.exe"
    popen = FakePopen()
    assert desktop.relaunch_outside(app, exe, [], temp_dir=tmp_path, popen=popen) is False
    assert popen.calls == []


def test_self_delete_passes_the_path_outside_the_command(tmp_path):
    exe = Path("C:/Users/Ana María/AppData/Local/Temp/memex-uninstall-1.exe")
    popen = FakePopen()
    desktop.self_delete(exe, popen=popen)
    ((argv, kwargs),) = popen.calls
    assert not any("Ana" in part for part in argv)
    assert kwargs["env"][desktop.SELF_DELETE_ENV] == str(exe)


@windows_only
def test_self_delete_waits_for_the_file_to_unlock_then_deletes_it(tmp_path):
    import time
    exe = tmp_path / "Ana María" / "memex-uninstall-1.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"exe")
    handle = open(exe, "rb")              # Python's open() on Windows blocks deletion
    try:
        desktop.self_delete(exe)
        time.sleep(2)
        assert exe.exists()
    finally:
        handle.close()
    deadline = time.monotonic() + 20
    while exe.exists() and time.monotonic() < deadline:
        time.sleep(0.2)
    assert not exe.exists()
