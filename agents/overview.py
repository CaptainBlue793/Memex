# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  agents/overview.py
#  Answers about the whole collection, straight from the index: "How many
#  projects do I have?" and "What have I been working on lately?".
#
#  Retrieval can't answer these: it reads the ~8 best passages, so it can't
#  count, and it has no sense of time. These answers read every indexed path
#  instead (and each file's modified time on disk), with no AI call — they
#  come back in well under a second and are right by construction.
# ─────────────────────────────────────────

import os
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from agents.projects import Project, find_projects, has_git, project_of
from agents.query_agent import RetrievalFilters, passes_filters
from agents.summarizer import SummarizerResponse
from storage.manifest import Manifest

RECENT_DAYS = 14              # what "lately" means
RECENT_FALLBACK = 10          # files listed when nothing changed in that time
MAX_PROJECTS_LISTED = 20
MAX_RECENT_GROUPS = 8
_NEWEST_PER_GROUP = 3
_DAY = 86400

_NOTHING_INDEXED = "I haven't indexed any files yet."


def ago(ts: float, now: float) -> str:
    """How long ago, in words: "today", "yesterday", "3 days ago", "2 weeks ago" …"""
    days = (now - ts) / _DAY
    if days < 1:
        return "today"
    if days < 2:
        return "yesterday"
    if days < 14:
        return f"{int(days)} days ago"
    if days < 60:
        return f"{int(days) // 7} weeks ago"
    if days < 365:
        return f"{int(days) // 30} months ago"
    years = int(days) // 365
    return f"{years} year{_s(years)} ago"


def file_mtime(path: str) -> float | None:
    """The file's modified time on disk, or None if it's gone."""
    try:
        return os.stat(path).st_mtime
    except OSError:
        return None


def short_folder(path: str | Path) -> str:
    """The last two parts of a folder after its drive: "/home/notes" -> "home/notes"."""
    p = Path(path)
    parts = p.parts[1:] if p.anchor else p.parts
    return "/".join(parts[-2:]) or str(p)


def _s(n: int) -> str:
    return "" if n == 1 else "s"


def filter_note(filters: RetrievalFilters) -> str:
    """A last line saying only files in the active filters were counted, else nothing."""
    if not filters.active:
        return ""
    return f"\n\n_Only files in the current filter ({filters.describe()}) are counted._"


class OverviewResponder:
    """
    Usage:
        OverviewResponder(manifest).projects()   # "You have **6 projects** …"
        OverviewResponder(manifest).recent()     # "In the last 14 days …"

    `roots` are the watched folders (None: read them from the settings when
    answering); `now`, `mtime` and `has_git` can be replaced in tests.
    """

    def __init__(
        self,
        manifest: Manifest,
        roots: Sequence[str | Path] | None = None,
        *,
        now: Callable[[], float] = time.time,
        mtime: Callable[[str], float | None] = file_mtime,
        has_git: Callable[[Path], bool] = has_git,
    ):
        self.manifest = manifest
        self._roots = roots
        self._now = now
        self._mtime = mtime
        self._has_git = has_git

    # ── Shared ─────────────────────────────

    def _projects(self, paths: list[str]) -> list[Project]:
        roots = self._roots
        if roots is None:
            from ingestion.watcher import watched_roots      # heavy module; only when answering
            roots = watched_roots()
        return find_projects(paths, roots, self._has_git)

    @staticmethod
    def _in_scope(paths: list[str], filters: RetrievalFilters) -> list[str]:
        return [p for p in paths if passes_filters(p, filters)] if filters.active else paths

    # ── How many projects ──────────────────

    def projects(self, filters: RetrievalFilters | None = None) -> SummarizerResponse:
        filters = filters or RetrievalFilters()
        paths = self.manifest.all_indexed_paths()
        if not paths:
            return SummarizerResponse(text=_NOTHING_INDEXED, sources=[])

        shown: list[tuple[Project, float | None]] = []
        for project in self._projects(paths):
            scope = self._in_scope(list(project.files), filters)
            if not scope:
                continue
            times = [t for t in map(self._mtime, scope) if t is not None]
            shown.append((project, max(times) if times else None))

        if not shown:
            text = ("I didn't find any projects. A project is a folder with a git "
                    "repository or a project file such as `pyproject.toml` or `package.json`.")
            return SummarizerResponse(text=text + filter_note(filters), sources=[])

        # Newest change first; projects with no readable time last, by name.
        shown.sort(key=lambda item: (item[1] is None, -(item[1] or 0), item[0].folder.name.lower()))
        listed = shown[:MAX_PROJECTS_LISTED]
        now = self._now()
        lines = [f"You have **{len(shown)} project{_s(len(shown))}** on this computer:"]
        for project, changed in listed:
            line = f"- **{project.folder.name}** in `{project.folder.parent}`"
            if project.kinds:
                line += " · " + " · ".join(project.kinds)
            if changed is not None:
                line += f" · changed {ago(changed, now)}"
            lines.append(line)
        if len(shown) > len(listed):
            lines.append(f"…and {len(shown) - len(listed)} more.")

        return SummarizerResponse(
            text="\n".join(lines) + filter_note(filters),
            sources=[project.folder.name for project, _ in listed],
            files=[str(project.folder) for project, _ in listed],
        )

    # ── What changed lately ────────────────

    def recent(self, filters: RetrievalFilters | None = None) -> SummarizerResponse:
        filters = filters or RetrievalFilters()
        paths = self.manifest.all_indexed_paths()
        if not paths:
            return SummarizerResponse(text=_NOTHING_INDEXED, sources=[])

        scope = self._in_scope(paths, filters)
        timed = sorted(
            ((p, t) for p in scope if (t := self._mtime(p)) is not None),
            key=lambda item: -item[1],
        )
        if not timed:
            text = ("No indexed files are in the current filter." if filters.active and not scope
                    else "I couldn't find any of your indexed files on disk.")
            return SummarizerResponse(text=text + filter_note(filters), sources=[])

        now = self._now()
        recent = [(p, t) for p, t in timed if t >= now - RECENT_DAYS * _DAY]
        if not recent:
            listed = timed[:RECENT_FALLBACK]
            lines = [f"Nothing changed in the last {RECENT_DAYS} days. "
                     "These are the files you changed most recently:"]
            lines += [f"- `{Path(p).name}` in `{Path(p).parent}` · {ago(t, now)}" for p, t in listed]
        else:
            lines, listed = self._recent_groups(paths, recent, now)

        # The chips under the answer are the files the text names, in its order.
        files = [p for p, _ in listed]
        return SummarizerResponse(
            text="\n".join(lines) + filter_note(filters),
            sources=[Path(p).name for p in files],
            files=files,
        )

    def _recent_groups(
        self, paths: list[str], recent: list[tuple[str, float]], now: float
    ) -> tuple[list[str], list[tuple[str, float]]]:
        """
        Recent files grouped by project, else by folder, newest group first: the
        answer's lines, and the files they name (for the chips).
        """
        projects = self._projects(paths)
        # Keyed by folder, not name: two projects called "api" stay apart.
        groups: dict[Path, list[tuple[str, float]]] = {}
        is_project: set[Path] = set()
        for path, t in recent:                      # already newest first
            project = project_of(path, projects)
            folder = project.folder if project else Path(path).parent
            if project:
                is_project.add(folder)
            groups.setdefault(folder, []).append((path, t))

        def label(folder: Path) -> str:
            return folder.name if folder in is_project else short_folder(folder)

        # Two groups with the same label are told apart by their parent folder.
        labels = [label(folder) for folder in groups]
        shown = list(groups.items())[:MAX_RECENT_GROUPS]

        n, g = len(recent), len(groups)
        lines = [f"In the last {RECENT_DAYS} days you changed **{n} file{_s(n)}** "
                 f"in {g} place{_s(g)}:"]
        named: list[tuple[str, float]] = []
        for folder, items in shown:
            name = label(folder)
            if labels.count(name) > 1:
                name = short_folder(folder)
            newest = items[:_NEWEST_PER_GROUP]
            named += newest
            listed = ", ".join(f"`{Path(p).name}` ({ago(t, now)})" for p, t in newest)
            lines.append(f"- **{name}** · {len(items)} file{_s(len(items))}: {listed}")
        if g > MAX_RECENT_GROUPS:
            more = g - MAX_RECENT_GROUPS
            lines.append(f"…and {more} more place{_s(more)}.")
        return lines, named
