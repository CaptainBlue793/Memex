# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_appearance.py
#  Light or dark: the saved preference, else the
#  operating system's setting, else light.
# ─────────────────────────────────────────

import ast
import subprocess
import sys
import types
from pathlib import Path

import pytest

from utils import appearance


class _FakeWinreg(types.SimpleNamespace):
    """Just enough of winreg for system_mode()."""

    def __init__(self, value=None, missing=False):
        super().__init__(HKEY_CURRENT_USER=object(), value=value, missing=missing, opened=[])

    def OpenKey(self, root, path):  # noqa: N802 (winreg's name)
        if self.missing:
            raise FileNotFoundError(path)
        self.opened.append(path)
        return self

    def QueryValueEx(self, key, name):  # noqa: N802
        assert name == "AppsUseLightTheme"
        return self.value, 4

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _on_windows(monkeypatch, fake):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "winreg", fake)


def test_registry_light_dark_and_missing(monkeypatch):
    fake = _FakeWinreg(value=1)
    _on_windows(monkeypatch, fake)
    assert appearance.system_mode() == "light"
    assert fake.opened == [r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"]
    _on_windows(monkeypatch, _FakeWinreg(value=0))
    assert appearance.system_mode() == "dark"
    _on_windows(monkeypatch, _FakeWinreg(missing=True))      # older Windows: no such key
    assert appearance.system_mode() == "light"


def test_gsettings_dark_missing_and_hanging(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    calls = []

    def answer(stdout=None, raises=None):
        def run(cmd, **kwargs):
            calls.append((cmd, kwargs))
            if raises:
                raise raises
            return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")
        return run

    monkeypatch.setattr(subprocess, "run", answer(stdout="'prefer-dark'\n"))
    assert appearance.system_mode() == "dark"
    assert calls[0][0] == ["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"]
    assert calls[0][1]["timeout"] == 2
    monkeypatch.setattr(subprocess, "run", answer(stdout="'default'\n"))
    assert appearance.system_mode() == "light"
    monkeypatch.setattr(subprocess, "run", answer(raises=FileNotFoundError("gsettings")))
    assert appearance.system_mode() == "light"
    monkeypatch.setattr(subprocess, "run", answer(raises=subprocess.TimeoutExpired("gsettings", 2)))
    assert appearance.system_mode() == "light"


def test_other_platforms_are_light(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert appearance.system_mode() == "light"


@pytest.mark.parametrize("raw, expected", [
    ("Dark ", "dark"), ("LIGHT", "light"), ("system", "system"), ("blue", "system"), ("", "system"),
])
def test_preference_is_forgiving(monkeypatch, raw, expected):
    monkeypatch.setenv("MEMEX_THEME", raw)
    assert appearance.preference() == expected


def test_preference_unset_is_system(monkeypatch):
    monkeypatch.delenv("MEMEX_THEME", raising=False)
    assert appearance.preference() == "system"


def test_save_preference_round_trip(monkeypatch, tmp_path):
    monkeypatch.setenv("MEMEX_HOME", str(tmp_path))
    monkeypatch.setenv("MEMEX_THEME", "system")              # restored afterwards
    appearance.save_preference("dark")
    assert appearance.preference() == "dark"
    assert "MEMEX_THEME=dark" in (tmp_path / ".env").read_text(encoding="utf-8")
    with pytest.raises(ValueError):
        appearance.save_preference("blue")


@pytest.mark.parametrize("pref, system, expected", [
    ("light", "dark", "light"), ("dark", "light", "dark"),
    ("system", "dark", "dark"), ("system", "light", "light"),
])
def test_resolved_mode(monkeypatch, pref, system, expected):
    monkeypatch.setenv("MEMEX_THEME", pref)
    monkeypatch.setattr(appearance, "system_mode", lambda: system)
    assert appearance.resolved_mode() == expected


def test_standard_library_only():
    tree = ast.parse(Path(appearance.__file__).read_text(encoding="utf-8"))
    names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module.split(".")[0] for n in ast.walk(tree)
              if isinstance(n, ast.ImportFrom) and n.module and n.level == 0}
    assert names <= set(sys.stdlib_module_names) | {"__future__", "utils"}, names
