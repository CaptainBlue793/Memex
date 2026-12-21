"""Memex Setup.

    python -m installer [--payload ZIP] [--uv PATH]     open the setup wizard
    python -m installer --uninstall --app-dir DIR       open the uninstaller

Also runs by path (python installer/__main__.py ...), which is how the
"Installed apps" entry starts the uninstaller when Memex was installed
from source.
"""
from __future__ import annotations

import sys
from pathlib import Path

if __package__ in (None, ""):          # run by path: make the repo importable instead of installer/
    sys.path[0] = str(Path(__file__).resolve().parent.parent)

import argparse  # noqa: E402
import os  # noqa: E402
import platform  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
from collections.abc import Mapping  # noqa: E402

from installer.bundle import BUNDLED_PAYLOAD, BUNDLED_UV, bundled  # noqa: E402
from installer.choices import default_dirs, read_record, read_settings_folders  # noqa: E402
from installer.bundle import is_frozen  # noqa: E402
from installer.desktop import registered_location as _registered_location  # noqa: E402
from installer.desktop import relaunch_outside, self_delete  # noqa: E402
from installer.make_payload import DEFAULT_OUT as DEFAULT_PAYLOAD  # noqa: E402
from installer.make_payload import build_payload  # noqa: E402
from installer.wizard import WizardState  # noqa: E402
from utils.system_check import TIERS  # noqa: E402

UV_HELP = ("Memex Setup needs uv to build Memex's Python environment, and couldn't find it.\n\n"
           "Install it from https://docs.astral.sh/uv/ (one command), then run setup again.")

SetupWindow = None       # the Qt classes are imported in main(), so --help works without a screen
UninstallWindow = None


def registered_location() -> Path | None:
    return _registered_location() if platform.system() == "Windows" else None


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m installer", description="Install or remove Memex.")
    parser.add_argument("--payload", help="the zip of Memex's files (built from git if missing)")
    parser.add_argument("--uv", help="path to uv (default: the one on PATH)")
    parser.add_argument("--uninstall", action="store_true", help="remove an installed Memex")
    parser.add_argument("--app-dir", help="the Memex app folder to remove (with --uninstall)")
    parser.add_argument("--cleanup-self", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.uninstall and not args.app_dir:
        parser.error("--uninstall needs --app-dir")
    return args


def find_payload(given: str | None) -> Path:
    if given:
        return Path(given)
    inside = bundled(BUNDLED_PAYLOAD)
    if inside is not None:
        return inside
    if not DEFAULT_PAYLOAD.is_file():
        build_payload(DEFAULT_PAYLOAD)
    return DEFAULT_PAYLOAD


def find_uv(given: str | None) -> Path | None:
    if given:
        return Path(given)
    inside = bundled(BUNDLED_UV)
    if inside is not None:
        return inside
    found = shutil.which("uv")
    return Path(found) if found else None


def build_state(system: str, *, env: Mapping[str, str] | None = None,
                home: Path | None = None) -> WizardState:
    """The wizard's starting point: default folders, or those of an earlier install."""
    env = os.environ if env is None else env
    app_dir, data_dir = default_dirs(system, env)
    state = WizardState(system=system, app_dir=app_dir, data_dir=data_dir, home=home or Path.home())
    for candidate in (registered_location(), app_dir):
        record = read_record(candidate) if candidate else None
        if record is not None:
            state.upgrade = record
            state.app_dir = Path(candidate)
            if record.data_dir:
                state.data_dir = Path(record.data_dir)
                try:
                    text = (state.data_dir / "settings.yaml").read_text(encoding="utf-8")
                    state.folders = read_settings_folders(text) or []
                except OSError:
                    pass
            state.tier = next((t for t in TIERS if t.key == record.tier), None)
            break
    return state


def _explain(text: str) -> None:
    from PySide6.QtWidgets import QMessageBox
    QMessageBox.critical(None, "Memex Setup", text)


def _run_app(window) -> int:
    from PySide6.QtWidgets import QApplication
    window.show()
    return QApplication.instance().exec()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    frozen_uninstall = args.uninstall and is_frozen() and platform.system() == "Windows"
    if frozen_uninstall and not args.cleanup_self:
        # Running from <app>/uninstall.exe: hand over to a copy outside the folder it deletes.
        if relaunch_outside(Path(args.app_dir), Path(sys.executable),
                            ["--uninstall", "--app-dir", args.app_dir],
                            temp_dir=Path(tempfile.gettempdir())):
            return 0
    global SetupWindow, UninstallWindow
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("Memex Setup")
    if SetupWindow is None:
        from installer.ui.window import SetupWindow
    if UninstallWindow is None:
        from installer.ui.uninstall import UninstallWindow
    system = platform.system()

    if args.uninstall:
        code = _run_app(UninstallWindow(Path(args.app_dir), system))
        if frozen_uninstall and args.cleanup_self:
            self_delete(Path(sys.executable))
        return code

    uv = find_uv(args.uv)
    if uv is None:
        _explain(UV_HELP)
        return 1
    from installer.ui.progress import FinishPage, InstallPage
    install = InstallPage(payload=find_payload(args.payload), uv=uv, system=system)
    window = SetupWindow(build_state(system), install_page=install, finish_page=FinishPage())
    return _run_app(window)


if __name__ == "__main__":
    sys.exit(main())
