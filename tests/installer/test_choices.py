"""Install choices: default folders, sizes, settings files and the install record."""
import subprocess
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath

import yaml

from installer import choices as ch
from utils.system_check import TIERS

REPO = Path(__file__).resolve().parents[2]


def test_installer_imports_no_app_code():
    code = ("import sys, installer.choices; "
            "print(sorted(m for m in ('utils.model_manager', 'torch', 'yaml', 'dotenv') "
            "if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], cwd=REPO,
                         capture_output=True, text=True, check=True).stdout.strip()
    assert out == "[]"


def test_default_dirs_per_platform():
    app, data = ch.default_dirs("Windows", {"LOCALAPPDATA": r"C:\L"})
    assert PureWindowsPath(app) == PureWindowsPath(r"C:\L\Programs\Memex")
    assert PureWindowsPath(data) == PureWindowsPath(r"C:\L\Memex\data")
    app, data = ch.default_dirs("Linux", {"HOME": "/h"})
    assert PurePosixPath(app.as_posix()) == PurePosixPath("/h/.local/share/memex/app")
    assert PurePosixPath(data.as_posix()) == PurePosixPath("/h/.local/share/memex/data")


def test_default_folders_tick_documents_and_desktop(tmp_path):
    for name in ("Documents", "Desktop", "Downloads"):
        (tmp_path / name).mkdir()
    folders = ch.default_folders(tmp_path)
    assert [(label, ticked) for label, _, ticked in folders] == [
        ("Documents", True), ("Desktop", True), ("Downloads", False)]
    assert folders[0][1] == tmp_path / "Documents"


def test_env_update_keeps_other_keys_and_comments():
    old = "# mine\nANTHROPIC_API_KEY=sk-x\nOLLAMA_MODEL=old\n"
    new = ch.update_env(old, ch.model_env(TIERS[1]))
    lines = new.splitlines()
    assert "# mine" in lines and "ANTHROPIC_API_KEY=sk-x" in lines
    assert "OLLAMA_MODEL=qwen3:8b" in lines and "OLLAMA_MODEL=old" not in lines
    assert lines.count("OLLAMA_NUM_CTX=8192") == 1
    assert "EMBED_MODEL=BAAI/bge-m3" in lines
    assert "RERANKER_MODEL=BAAI/bge-reranker-v2-m3" in lines
    assert ch.update_env(new, ch.model_env(TIERS[1])) == new   # idempotent


def test_settings_update_replaces_only_the_folders():
    old = 'watch:\n  directories: ["~"]\nother: 1\n'
    new = ch.update_settings(old, ["~/Documents"])
    assert yaml.safe_load(new) == {"watch": {"directories": ["~/Documents"]}, "other": 1}


def test_settings_update_quotes_awkward_paths():
    folders = [r"C:\Users\Zoë Smith\Notes: 2026", "~/it's here"]
    assert yaml.safe_load(ch.update_settings("", folders)) == {"watch": {"directories": folders}}


def test_record_round_trip_and_broken_record(tmp_path):
    rec = ch.InstallRecord(version="0.1.0", data_dir=str(tmp_path / "d"), tier="high",
                           files=["main.py", "ui/app.py"], installed_at="2026-12-20T10:00:00")
    ch.write_record(tmp_path, rec)
    assert ch.read_record(tmp_path) == rec
    (tmp_path / "install.json").write_text("{not json", encoding="utf-8")
    assert ch.read_record(tmp_path) is None
    assert ch.read_record(tmp_path / "missing") is None


def test_space_by_drive_splits_app_and_ollama(tmp_path):
    tier = TIERS[0]
    c = ch.InstallChoices(tier=tier, app_dir=Path(r"D:\Apps\Memex"),
                          data_dir=Path(r"D:\Data"), folders=["~"])
    split = ch.space_by_drive(c, Path(r"C:\Users\u\.ollama\models"))
    assert split == {Path("D:\\"): ch.space_needed_gb(tier),
                     Path("C:\\"): ch.SIZES_GB[tier.llm]}
    same = ch.space_by_drive(c, Path(r"D:\ollama"))
    assert same == {Path("D:\\"): ch.space_needed_gb(tier) + ch.SIZES_GB[tier.llm]}


def test_upgrade_needs_less_space():
    assert ch.space_needed_gb(TIERS[0], upgrade=True) < ch.space_needed_gb(TIERS[0])


def test_ollama_models_dir(tmp_path):
    assert ch.ollama_models_dir("Windows", {"OLLAMA_MODELS": r"E:\m"}) == Path(r"E:\m")
    assert ch.ollama_models_dir("Linux", {"HOME": "/h"}).as_posix() == "/h/.ollama/models"


def test_watched_folders_are_read_back_from_settings():
    text = ch.update_settings("other: 1\n", [r"D:\Notes", "~/Desktop"])
    assert ch.read_settings_folders(text) == [r"D:\Notes", "~/Desktop"]
    assert ch.read_settings_folders('watch:\n  directories: ["~"]\n') == ["~"]
    assert ch.read_settings_folders("watch:\n  directories:\n    - ~/Documents\n    - 'D:/x'\n") == [
        "~/Documents", "D:/x"]
    assert ch.read_settings_folders("other: 1\n") is None


def test_read_record_ignores_unknown_keys(tmp_path):
    import json
    (tmp_path / ch.RECORD_FILE).write_text(json.dumps({
        "version": "0.2.0", "data_dir": "D", "tier": "low", "files": ["main.py"],
        "installed_at": "then", "shortcuts": [], "future_field": 1}), encoding="utf-8")
    record = ch.read_record(tmp_path)
    assert record is not None
    assert (record.version, record.tier, record.files) == ("0.2.0", "low", ["main.py"])
