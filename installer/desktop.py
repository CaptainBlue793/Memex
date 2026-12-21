"""Launchers, shortcuts, the Windows "Installed apps" entry, and uninstall.

Paths are never pasted into a shell script unescaped: Windows shortcuts are
made by PowerShell reading the paths from environment variables, the
launchers quote (and escape) the one path they carry, and everything else
is relative to the launcher's own folder.
"""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

from installer.choices import RECORD_FILE, read_record
from installer.runner import _rmtree

UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Memex"
ICON_ICO = Path("installer-assets") / "memex.ico"
ICON_PNG = Path("installer-assets") / "memex.png"
INSTALLER_MAIN = Path(__file__).resolve().parent / "__main__.py"
UNINSTALLER = "uninstall.exe"              # the frozen setup, copied into the app folder
SELF_DELETE_ENV = "MEMEX_SELF_DELETE"

# What Memex keeps in its data folder (config.yaml storage paths plus the settings files).
DATA_NAMES = (".env", "settings.yaml", "chroma", "chunks", "manifest.db", "chats.db",
              "memex.log", "install.log")
DATA_PREFIXES = ("manifest.db-", "chats.db-", "memex.")     # SQLite journals, rotated logs


# ── launchers ────────────────────────────────────────────────────

def _sh_quote(text: str) -> str:
    return "'" + text.replace("'", "'\\''") + "'"


def launcher_text(system: str, app_dir: Path, data_dir: Path) -> str:
    """The script that starts Memex with its data folder. Everything else is relative to the script."""
    if system == "Windows":
        data = str(data_dir).replace("%", "%%")
        return "\r\n".join([
            "@echo off",
            "chcp 65001 >nul",               # read the rest of this file as UTF-8
            f'set "MEMEX_HOME={data}"',
            'set "HF_HOME=%~dp0models"',
            'cd /d "%~dp0"',
            '".venv\\Scripts\\python.exe" main.py',
            "",
        ])
    return "\n".join([
        "#!/bin/sh",
        f"MEMEX_HOME={_sh_quote(Path(data_dir).as_posix())}",
        'HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd) || exit 1',
        'HF_HOME="$HERE/models"',
        "export MEMEX_HOME HF_HOME",
        'cd "$HERE" || exit 1',
        "exec ./.venv/bin/python main.py",
        "",
    ])


def write_launcher(system: str, app_dir: Path, data_dir: Path) -> Path:
    app_dir = Path(app_dir)
    app_dir.mkdir(parents=True, exist_ok=True)
    path = app_dir / ("launch.cmd" if system == "Windows" else "launch.sh")
    path.write_bytes(launcher_text(system, app_dir, data_dir).encode("utf-8"))
    if system != "Windows":
        path.chmod(0o755)
    return path


def _gui_python() -> str:
    exe = Path(sys.executable)
    windowed = exe.with_name("pythonw.exe")
    return str(windowed if windowed.is_file() else exe)


def uninstall_command(app_dir: Path) -> list[str]:
    """How the "Installed apps" entry starts the uninstaller."""
    if getattr(sys, "frozen", False):
        return [str(Path(app_dir) / UNINSTALLER), "--uninstall", "--app-dir", str(app_dir)]
    # From source: run the package's __main__.py by path, so no working folder is needed.
    return [_gui_python(), str(INSTALLER_MAIN), "--uninstall", "--app-dir", str(app_dir)]


def copy_uninstaller(app_dir: Path, exe: Path) -> Path:
    """Put a copy of the frozen setup in the app folder, for the Installed-apps entry."""
    target = Path(app_dir) / UNINSTALLER
    if not (target.exists() and target.resolve() == Path(exe).resolve()):
        shutil.copy2(exe, target)
    return target


def relaunch_outside(app_dir: Path, exe: Path, args: list[str], *, temp_dir: Path,
                     popen=None) -> bool:
    """An uninstaller inside the folder it deletes can't delete itself: start a copy from
    temp_dir instead. True if a copy was started (the caller should then exit)."""
    try:
        Path(exe).resolve().relative_to(Path(app_dir).resolve())
    except ValueError:
        return False
    copy = Path(temp_dir) / f"memex-uninstall-{os.getpid()}.exe"
    shutil.copy2(exe, copy)
    (popen or subprocess.Popen)([str(copy), *args, "--cleanup-self"], close_fds=True)
    return True


_PS_SELF_DELETE = r"""
$p = $env:MEMEX_SELF_DELETE
for ($i = 0; $i -lt 60; $i++) {
  if (-not (Test-Path -LiteralPath $p)) { break }
  try { Remove-Item -LiteralPath $p -Force -ErrorAction Stop; break } catch { Start-Sleep -Milliseconds 500 }
}
"""


def self_delete(exe: Path, *, popen=None) -> None:
    """Delete `exe` once it is no longer running (retries for ~30 s), without a window.
    The path travels in an environment variable, never inside the script."""
    env = {**os.environ, SELF_DELETE_ENV: str(exe)}
    (popen or subprocess.Popen)(
        ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
         "-Command", _PS_SELF_DELETE],
        env=env, close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


# ── shortcuts ────────────────────────────────────────────────────

_PS_SHORTCUTS = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$shell = New-Object -ComObject WScript.Shell
$dirs = @()
if ($env:MEMEX_DESKTOP -eq '1') {
  $d = $env:MEMEX_DESKTOP_DIR; if (-not $d) { $d = [Environment]::GetFolderPath('Desktop') }; $dirs += $d }
if ($env:MEMEX_MENU -eq '1') {
  $d = $env:MEMEX_MENU_DIR; if (-not $d) { $d = [Environment]::GetFolderPath('Programs') }; $dirs += $d }
foreach ($d in $dirs) {
  New-Item -ItemType Directory -Force -Path $d | Out-Null
  $lnk = Join-Path $d 'Memex.lnk'
  $s = $shell.CreateShortcut($lnk)
  $s.TargetPath = $env:MEMEX_TARGET
  $s.WorkingDirectory = $env:MEMEX_WORKDIR
  $s.IconLocation = $env:MEMEX_ICON
  $s.Description = 'Memex - ask questions about your own files'
  $s.WindowStyle = 7
  $s.Save()
  Write-Output $lnk
}
"""


def _xdg_desktop(home: Path) -> Path:
    tool = shutil.which("xdg-user-dir")
    if tool:
        try:
            out = subprocess.run([tool, "DESKTOP"], capture_output=True, text=True, timeout=5).stdout.strip()
            if out:
                return Path(out)
        except (OSError, subprocess.SubprocessError):
            pass
    return home / "Desktop"


def _desktop_entry_text(launcher: Path, icon: Path) -> str:
    exec_path = launcher.as_posix()
    for ch in ("\\", '"', "`", "$"):
        exec_path = exec_path.replace(ch, "\\" + ch)
    exec_path = exec_path.replace("%", "%%")
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Name=Memex",
        "Comment=Ask questions about your own files",
        f'Exec="{exec_path}"',
        f"Icon={icon.as_posix()}",
        "Terminal=true",
        "Categories=Office;Utility;",
        "",
    ])


def create_shortcuts(system: str, app_dir: Path, launcher: Path, *, desktop: bool, menu: bool,
                     env: Mapping[str, str] | None = None,
                     desktop_dir: Path | None = None, menu_dir: Path | None = None) -> list[Path]:
    """Make the chosen shortcuts and return their paths."""
    app_dir, launcher = Path(app_dir), Path(launcher)
    if not (desktop or menu):
        return []
    if system == "Windows":
        ps_env = dict(os.environ,
                      MEMEX_TARGET=str(launcher), MEMEX_WORKDIR=str(app_dir),
                      MEMEX_ICON=str(app_dir / ICON_ICO),
                      MEMEX_DESKTOP="1" if desktop else "0", MEMEX_MENU="1" if menu else "0",
                      MEMEX_DESKTOP_DIR=str(desktop_dir or ""), MEMEX_MENU_DIR=str(menu_dir or ""))
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-Command", _PS_SHORTCUTS],
            env=ps_env, capture_output=True, timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode != 0:
            raise OSError("couldn't create the shortcuts: "
                          + result.stderr.decode("utf-8", "replace").strip()[:300])
        return [Path(line) for line in result.stdout.decode("utf-8", "replace").splitlines() if line.strip()]

    env = os.environ if env is None else env
    home = Path(env["HOME"]) if env.get("HOME") else Path.home()
    text = _desktop_entry_text(launcher, app_dir / ICON_PNG)
    made = []
    targets = []
    if menu:
        targets.append(menu_dir or home / ".local" / "share" / "applications")
    if desktop:
        where = desktop_dir or _xdg_desktop(home)
        if where.is_dir():
            targets.append(where)
    for folder in targets:
        folder.mkdir(parents=True, exist_ok=True)
        entry = folder / "memex.desktop"
        entry.write_text(text, encoding="utf-8")
        entry.chmod(0o755)
        made.append(entry)
    return made


# ── Windows "Installed apps" ─────────────────────────────────────

def _folder_kb(folder: Path) -> int:
    total = 0
    for root, _, files in os.walk(folder):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total // 1024


def register_windows(app_dir: Path, version: str, *, key: str = UNINSTALL_KEY,
                     size_kb: int | None = None) -> None:
    import winreg
    app_dir = Path(app_dir)
    command = subprocess.list2cmdline(uninstall_command(app_dir))
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_WRITE) as k:
        for name, value in (("DisplayName", "Memex"), ("DisplayVersion", version),
                            ("Publisher", "Memex"), ("InstallLocation", str(app_dir)),
                            ("DisplayIcon", str(app_dir / ICON_ICO)),
                            ("UninstallString", command)):
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
        size = _folder_kb(app_dir) if size_kb is None else size_kb
        for name, value in (("NoModify", 1), ("NoRepair", 1), ("EstimatedSize", min(size, 0xFFFFFFFF))):
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, value)


def unregister_windows(*, key: str = UNINSTALL_KEY) -> None:
    import winreg
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
    except FileNotFoundError:
        pass


def registered_location(*, key: str = UNINSTALL_KEY) -> Path | None:
    """InstallLocation of an earlier install, from the registry (Windows only)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            return Path(winreg.QueryValueEx(k, "InstallLocation")[0])
    except (ImportError, OSError):
        return None


def memex_running(port: int = 8501, timeout: float = 0.5) -> bool:
    """Whether something answers on Memex's port (Memex is open, or another app uses it)."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


# ── uninstall ────────────────────────────────────────────────────

def _is_memex_data(name: str) -> bool:
    return name in DATA_NAMES or name.startswith(DATA_PREFIXES)


def _remove_data(data_dir: Path) -> list[str]:
    """Remove Memex's own files from the data folder; anything else in it stays."""
    removed = []
    if not data_dir.is_dir():
        return removed
    for item in data_dir.iterdir():
        if _is_memex_data(item.name):
            if item.is_dir() and not item.is_symlink():
                _rmtree(item)
            else:
                item.unlink(missing_ok=True)
    try:
        data_dir.rmdir()                       # only if nothing else was in it
        removed.append(f"Your index and settings: {data_dir}")
    except OSError:
        removed.append(f"Your index and settings in {data_dir} (other files there were kept)")
    return removed


def uninstall(app_dir: Path, *, keep_data: bool, system: str, key: str = UNINSTALL_KEY) -> list[str]:
    """Remove Memex. Returns what was removed, as lines to show the person."""
    app_dir = Path(app_dir)
    record = read_record(app_dir)
    if record is None or not (app_dir / RECORD_FILE).is_file():
        raise ValueError(f"{app_dir} doesn't look like a Memex install (no {RECORD_FILE}).")
    removed: list[str] = []
    # The folder first: if a file in it is locked, the shortcuts and the Installed-apps
    # entry are still there for the next try.
    _rmtree(app_dir)
    for shortcut in record.shortcuts:
        path = Path(shortcut)
        if path.suffix.lower() in (".lnk", ".desktop") and path.is_file():
            path.unlink()
            removed.append(f"Shortcut: {path}")
    if system == "Windows":
        unregister_windows(key=key)
        removed.append("The Memex entry in Installed apps")
    removed.insert(0, f"Memex: {app_dir}")
    if not keep_data and record.data_dir:
        removed.extend(_remove_data(Path(record.data_dir)))
    return removed
