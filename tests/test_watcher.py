# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_watcher.py
#  Unit tests for ingestion/watcher.py — path
#  exclusion and the delete/move event handlers.
#  No real filesystem watching: handlers are
#  driven with synthetic events and fakes.
# ─────────────────────────────────────────

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from ingestion.watcher import (
    MemexEventHandler,
    remove_file,
    should_index_path,
    should_track_path,
)

# Mirrors the real config: Memex's own tree and generated data dirs are excluded.
GLOBS = [
    "**/data/**",
    "C:/Users/testuser/OneDrive/Desktop/Software Development/Memex/**",
    "**/.env",
]
DIR_NAMES = {"AppData", "node_modules", "__pycache__", ".git"}


class _Event:
    """Minimal stand-in for a watchdog FileSystemEvent."""

    def __init__(self, src_path: str, dest_path: str = "", is_directory: bool = False):
        self.src_path = src_path
        self.dest_path = dest_path
        self.is_directory = is_directory


@pytest.fixture
def handler():
    """
    Event handler wired to mocks, with the real exclusion rules.

    The debounce is set far beyond the test run so any scheduled re-index stays
    pending (inspectable, never fired); teardown cancels the timers so no
    background thread outlives the test.
    """
    h = MemexEventHandler(
        manifest=MagicMock(),
        vector_store=MagicMock(),
        chunker=MagicMock(),
        embedder=MagicMock(),
        debounce_seconds=3600,
        exclude_globs=GLOBS,
        exclude_dir_names=DIR_NAMES,
    )
    yield h
    for timer in h._timers.values():
        timer.cancel()


# ── Path exclusion ─────────────────────────

class TestShouldTrackPath:

    def test_accepts_a_normal_note(self):
        assert should_track_path("C:/Users/testuser/notes/ideas.md", GLOBS, DIR_NAMES)

    def test_rejects_unsupported_extension(self):
        assert not should_track_path("C:/Users/testuser/backup.zip", GLOBS, DIR_NAMES)

    def test_rejects_excluded_directory_name(self):
        assert not should_track_path(
            "C:/Users/testuser/proj/node_modules/readme.md", GLOBS, DIR_NAMES
        )

    def test_rejects_glob_match(self):
        assert not should_track_path("C:/Users/testuser/proj/data/dump.json", GLOBS, DIR_NAMES)

    def test_works_for_paths_that_do_not_exist(self):
        """Deletes arrive after the file is gone — the check must not stat it."""
        gone = Path("C:/Users/testuser/notes/vanished.md")
        assert not gone.exists()
        assert should_track_path(gone, GLOBS, DIR_NAMES)

    def test_index_check_is_stricter_than_track_check(self, tmp_path):
        """Anything index-worthy is track-worthy; the reverse need not hold."""
        p = tmp_path / "real.md"
        p.write_text("hello")
        # pytest's tmp_path sits under AppData, which DIR_NAMES excludes — drop
        # it here so this exercises the index/track distinction, not that rule.
        dir_names = DIR_NAMES - {"AppData"}
        assert should_index_path(p, GLOBS, dir_names)
        assert should_track_path(p, GLOBS, dir_names)


# ── Delete handling ────────────────────────

class TestOnDeleted:

    def test_removes_a_watched_file(self, handler):
        handler.on_deleted(_Event("C:/Users/testuser/notes/ideas.md"))
        handler.manifest.get_file.assert_called()

    def test_ignores_directories(self, handler):
        handler.on_deleted(_Event("C:/Users/testuser/notes", is_directory=True))
        handler.manifest.get_file.assert_not_called()

    def test_ignores_excluded_path(self, handler):
        handler.on_deleted(_Event("C:/Users/testuser/proj/data/dump.json"))
        handler.manifest.get_file.assert_not_called()

    @pytest.mark.parametrize("name", ["manifest.db-wal", "manifest.db-shm", "manifest.db"])
    def test_ignores_memex_own_sqlite_churn(self, handler, name):
        """
        Regression: SQLite constantly creates and deletes these next to the
        manifest. Unfiltered, each delete wrote to the manifest, which dirtied
        the WAL, which fired another delete — a loop that filled the log file.
        """
        path = f"C:/Users/testuser/OneDrive/Desktop/Software Development/Memex/data/{name}"
        handler.on_deleted(_Event(path))
        handler.manifest.get_file.assert_not_called()
        handler.manifest.delete_file.assert_not_called()


# ── Move handling ──────────────────────────

class TestOnMoved:

    def test_removes_source_and_indexes_destination(self, handler):
        dest = "C:/Users/testuser/notes/new.md"
        handler.on_moved(_Event("C:/Users/testuser/notes/old.md", dest))
        handler.manifest.get_file.assert_called()          # source removal ran
        assert dest in handler._timers                     # destination queued

    def test_excluded_source_is_not_removed(self, handler):
        """Moving out of an excluded dir: nothing to remove, but still index."""
        dest = "C:/Users/testuser/notes/rescued.md"
        handler.on_moved(_Event("C:/Users/testuser/proj/data/old.md", dest))
        handler.manifest.get_file.assert_not_called()
        assert dest in handler._timers

    def test_excluded_destination_is_not_indexed(self, handler):
        """Moving into an excluded dir: remove the old entry, index nothing."""
        handler.on_moved(
            _Event(
                "C:/Users/testuser/notes/old.md",
                "C:/Users/testuser/proj/data/old.md",
            )
        )
        handler.manifest.get_file.assert_called()
        assert handler._timers == {}


# ── remove_file guard ──────────────────────

class TestRemoveFile:

    def test_skips_manifest_write_when_file_was_never_indexed(self):
        manifest, store = MagicMock(), MagicMock()
        manifest.get_file.return_value = None

        remove_file(Path("C:/Users/testuser/notes/never-indexed.md"), manifest, store)

        manifest.delete_file.assert_not_called()
        store.delete_by_file.assert_not_called()

    def test_removes_vectors_and_manifest_entry_when_indexed(self):
        manifest, store = MagicMock(), MagicMock()
        manifest.get_file.return_value = {"id": 1}
        manifest.get_chroma_ids.return_value = ["a", "b"]

        remove_file(Path("C:/Users/testuser/notes/real.md"), manifest, store)

        store.delete_by_file.assert_called_once()
        manifest.delete_file.assert_called_once()

    def test_keeps_manifest_entry_if_vector_deletion_fails(self):
        """Deleting the manifest row after a failed vector delete would desync."""
        manifest, store = MagicMock(), MagicMock()
        manifest.get_file.return_value = {"id": 1}
        manifest.get_chroma_ids.return_value = ["a"]
        store.delete_by_file.side_effect = RuntimeError("chroma down")

        remove_file(Path("C:/Users/testuser/notes/real.md"), manifest, store)

        manifest.delete_file.assert_not_called()


# ── Folders from MEMEX_HOME/settings.yaml ───

from ingestion import watcher


class TestUserSettings:

    def test_settings_folders_replace_config_folders(self, monkeypatch, tmp_path):
        monkeypatch.setenv("MEMEX_HOME", str(tmp_path))
        (tmp_path / "settings.yaml").write_text(
            'watch:\n  directories:\n    - "~/Documents"\n', encoding="utf-8")
        cfg = watcher._load_config()
        assert cfg["watch"]["directories"] == ["~/Documents"]
        assert cfg["watch"]["exclude_dirs"]          # the rest of config.yaml survives

    @pytest.mark.parametrize("body", ["watch: [unclosed", "just a string",
                                      "watch:\n  directories: []\n", "watch: 3\n"])
    def test_unusable_settings_file_reads_nothing_new(self, monkeypatch, tmp_path, body):
        # The user was told Memex reads only what they ticked: a broken file
        # must never widen that to config.yaml's whole profile ("~").
        monkeypatch.setenv("MEMEX_HOME", str(tmp_path))
        (tmp_path / "settings.yaml").write_text(body, encoding="utf-8")
        assert watcher._load_config()["watch"]["directories"] == []

    def test_a_single_folder_written_as_text_is_accepted(self, monkeypatch, tmp_path):
        monkeypatch.setenv("MEMEX_HOME", str(tmp_path))
        (tmp_path / "settings.yaml").write_text('watch:\n  directories: "~/Documents"\n', encoding="utf-8")
        assert watcher._load_config()["watch"]["directories"] == ["~/Documents"]

    def test_home_without_a_settings_file_uses_config(self, monkeypatch, tmp_path):
        monkeypatch.setenv("MEMEX_HOME", str(tmp_path))
        assert watcher._load_config()["watch"]["directories"] == ["~"]

    def test_no_home_means_config_only(self, monkeypatch):
        monkeypatch.delenv("MEMEX_HOME", raising=False)
        assert watcher._load_config()["watch"]["directories"] == ["~"]

    def test_data_folder_is_never_indexed(self, monkeypatch, tmp_path):
        monkeypatch.setenv("MEMEX_HOME", str(tmp_path))
        globs, _ = watcher.get_exclusions(watcher._load_config())
        assert f"{watcher.expand_path(str(tmp_path))}/**" in globs


def test_watched_roots_expand_the_configured_folders(monkeypatch):
    monkeypatch.setattr(watcher, "_load_config",
                        lambda: {"watch": {"directories": ["~/Docs", None]}})
    assert watcher.watched_roots() == [Path.home() / "Docs"]
