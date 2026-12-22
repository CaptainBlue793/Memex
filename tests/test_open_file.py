# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_open_file.py
#  Opening a source file. Nothing is really launched: the one function that
#  talks to the operating system is replaced.
# ─────────────────────────────────────────

import pytest

from utils import open_file as module
from utils.file_types import EXTENSION_MAP
from utils.open_file import open_file


@pytest.fixture
def launched(monkeypatch):
    calls = []
    monkeypatch.setattr(module, "_launch", lambda path: calls.append(("open", path)))
    monkeypatch.setattr(module, "_reveal", lambda path: calls.append(("reveal", path)))
    return calls


@pytest.mark.parametrize("name", ["a.pdf", "a.docx", "a.txt", "a.md", "a.csv", "a.html", "a.PNG", "a.pptx", "a.xlsx"])
def test_documents_open(launched, tmp_path, name):
    path = tmp_path / name
    path.touch()
    assert open_file(str(path)) is True
    assert launched == [("open", path)]


@pytest.mark.parametrize("name", ["a.py", "a.js", "a.sh", "a.rb", "a.ts", "a.bat", "a.exe", "a", "a.xlsm", "a.ipynb"])
def test_anything_that_could_run_is_only_shown_in_its_folder(launched, tmp_path, name):
    path = tmp_path / name
    path.touch()
    assert open_file(str(path)) is False
    assert launched == [("reveal", path)]


def test_openable_types_are_all_types_memex_indexes():
    assert module.OPENABLE <= set(EXTENSION_MAP)


def test_missing_file_is_reported_not_launched(launched, tmp_path):
    with pytest.raises(FileNotFoundError):
        open_file(str(tmp_path / "gone.pdf"))
    assert launched == []


def test_windows_reveal_keeps_spaces_and_commas_in_one_path(monkeypatch, tmp_path):
    commands = []
    monkeypatch.setattr(module.sys, "platform", "win32")
    monkeypatch.setattr(module.subprocess, "Popen", lambda cmd, **kw: commands.append(cmd))
    module._reveal(tmp_path / "a, b c.py")
    assert commands[0].endswith(f'/select,"{tmp_path / "a, b c.py"}"')


def test_a_folder_opens(launched, tmp_path):
    assert open_file(str(tmp_path)) is True
    assert launched == [("open", tmp_path)]
