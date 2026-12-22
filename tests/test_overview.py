# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_overview.py
#  The answers to "How many projects do I have?" and "What have I been
#  working on lately?". The clock, the files' modified times and the .git
#  check are all replaced, so nothing touches the disk but the manifest.
# ─────────────────────────────────────────

import gc
import re
import time
from datetime import datetime
from pathlib import Path

import pytest

from agents.overview import OverviewResponder, ago
from agents.query_agent import RetrievalFilters
from storage.manifest import Manifest

NOW, DAY = datetime(2026, 12, 22, 12).timestamp(), 86400


@pytest.fixture
def make(tmp_path):
    def _make(files: dict[str, float | None], git=()):
        m = Manifest(db_path=tmp_path / "m.db")
        m.init()
        # One transaction: upsert_file commits per file, and the speed test has 3,000.
        with m._conn() as conn:
            conn.executemany(
                "INSERT INTO files (file_path, file_hash, file_size_bytes, extension, "
                "chunk_count, indexed_at, updated_at) VALUES (?, 'h', 1, ?, 1, 'x', 'x')",
                [(str(Path(f"/home/{p}")), Path(p).suffix) for p in files],
            )
        times = {str(Path(f"/home/{p}")): None if d is None else NOW - d * DAY
                 for p, d in files.items()}
        gits = {Path(f"/home/{g}") for g in git}
        return OverviewResponder(m, ["/home"], now=lambda: NOW,
                                 mtime=lambda p: times[str(Path(p))], has_git=lambda d: d in gits)
    return _make


@pytest.mark.parametrize("days, text", [
    (0, "today"), (0.5, "today"), (-1, "today"), (1, "yesterday"), (3, "3 days ago"),
    (20, "2 weeks ago"), (90, "3 months ago"), (800, "2 years ago"),
])
def test_ago(days, text):
    assert ago(NOW - days * DAY, NOW) == text


# ── Projects ───────────────────────────────

def test_projects_newest_first(make):
    r = make({"old/pyproject.toml": 40, "new/package.json": 2}).projects()
    assert "You have **2 projects** on this computer:" in r.text
    assert r.text.index("**new**") < r.text.index("**old**")
    assert "Node · changed 2 days ago" in r.text
    assert r.files == [str(Path("/home/new")), str(Path("/home/old"))]


def test_one_project_is_singular(make):
    assert "**1 project**" in make({"a/setup.py": 1}).projects().text


def test_long_lists_are_cut_at_twenty(make):
    r = make({f"p{i}/setup.py": i for i in range(25)}).projects()
    assert r.text.count("\n- ") == 20 and "…and 5 more." in r.text


def test_no_projects_says_what_counts(make):
    assert "I didn't find any projects" in make({"notes/a.md": 1}).projects().text


def test_projects_respect_filters(make):
    r = make({"a/setup.py": 1, "a/x.pdf": 1, "b/setup.py": 1}).projects(
        RetrievalFilters(extensions=(".pdf",)))
    assert "**1 project**" in r.text and "**a**" in r.text
    assert "Only files in the current filter (.pdf) are counted." in r.text


def test_deleted_files_are_skipped(make):
    r = make({"a/setup.py": None, "a/main.py": 3}).projects()
    assert "changed 3 days ago" in r.text


# ── Recent work ────────────────────────────

def test_recent_groups_by_project_and_folder(make):
    r = make({"memex/setup.py": 30, "memex/app.py": 2, "notes/today.md": 0,
              "notes/old.md": 40}).recent()
    assert "you changed **2 files** in 2 places" in r.text
    assert "**memex** · 1 file: `app.py` (2 days ago)" in r.text
    assert "**home/notes**" in r.text and "old.md" not in r.text


def test_recent_falls_back_to_the_newest_files(make):
    r = make({f"n/f{i}.md": 20 + i for i in range(12)}).recent()
    assert r.text.startswith("Nothing changed in the last 14 days.")
    assert r.text.count("\n- ") == 10 and "f0.md" in r.text and "f11.md" not in r.text


def test_recent_on_an_empty_index(make):
    assert make({}).recent().text == "I haven't indexed any files yet."


def test_recent_when_every_file_is_gone(make):
    assert make({"a/x.md": None}).recent().text == \
        "I couldn't find any of your indexed files on disk."


def test_three_thousand_files_well_under_a_second(make):
    responder = make({f"p{i % 300}/f{i}.py": i % 30 for i in range(3000)})
    # Earlier tests' models (on the GPU) can be left for the cycle collector;
    # freeing them inside the timed part took ~2s. Clear them first.
    gc.collect()
    started = time.perf_counter()
    responder.projects()
    responder.recent()
    assert time.perf_counter() - started < 1.0


def test_same_named_projects_stay_apart(make):
    r = make({"work/api/setup.py": 1, "play/api/setup.py": 2}).recent()
    assert "**work/api** · 1 file" in r.text and "**play/api** · 1 file" in r.text


def test_recent_chips_are_the_files_named(make):
    r = make({f"n{g}/f{i}.md": 1 + g for g in range(4) for i in range(5)}).recent()
    assert [Path(f).name for f in r.files] == re.findall(r"`([^`]+)` \(", r.text)
