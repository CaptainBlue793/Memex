# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  agents/projects.py
#  Which folders are projects, worked out from the files in the index.
#
#  A project is a folder holding a project file (pyproject.toml, package.json
#  …) or a git repository. A README alone doesn't count: docs folders and
#  unpacked downloads have those too. A marker inside a folder that is already
#  a project belongs to it (Memex/docs/diagrams/package.json is part of Memex),
#  and a watched root is never a project, or a stray package.json in the home
#  folder would turn the whole profile into one. For the same reason a folder
#  with project files but no repository, holding repositories further down,
#  is a container rather than a project.
# ─────────────────────────────────────────

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

# Lower-case file name -> what it says the project is, in display order.
PROJECT_FILES: dict[str, str] = {
    "pyproject.toml": "Python",
    "setup.py": "Python",
    "requirements.txt": "Python",
    "environment.yml": "Conda",
    "package.json": "Node",
    "cargo.toml": "Rust",
    "pom.xml": "Java",
    "cmakelists.txt": "C/C++",
}
_KIND_ORDER = list(dict.fromkeys(PROJECT_FILES.values()))


@dataclass(frozen=True)
class Project:
    folder: Path
    kinds: tuple[str, ...]     # the project folder's own markers, deduped, "git" last
    files: tuple[str, ...]     # every indexed path inside the folder


def has_git(folder: Path) -> bool:
    """Whether the folder holds a git repository (.git is a folder, or a file in a worktree)."""
    return (folder / ".git").exists()


def find_projects(
    paths: Iterable[str],
    roots: Iterable[str | Path],
    has_git: Callable[[Path], bool] = has_git,
) -> list[Project]:
    """
    The projects among the folders of `paths` (indexed files), outermost only,
    sorted by folder. Only folders strictly inside one of `roots` (the watched
    folders; the home folder if none are given) can be projects, and only those
    are checked for .git.
    """
    root_list = [Path(r) for r in roots] or [Path.home()]
    path_list = [str(p) for p in paths]
    files = [Path(p) for p in path_list]

    def inside(folder: Path) -> bool:
        return any(folder != root and folder.is_relative_to(root) for root in root_list)

    # Every folder that holds indexed files, up to (not including) its root.
    folders: set[Path] = set()
    for file in files:
        for folder in file.parents:
            if folder in folders or not inside(folder):
                break
            folders.add(folder)

    markers: dict[Path, set[str]] = {}
    for file in files:
        kind = PROJECT_FILES.get(file.name.lower())
        if kind and file.parent in folders:
            markers.setdefault(file.parent, set()).add(kind)
    gits = {folder for folder in folders if has_git(folder)}

    # A folder with project files but no repository that holds repositories
    # further down is a container — a stray package.json on the Desktop above
    # Desktop/dev/* — not one project swallowing them all.
    candidates = markers.keys() | gits
    candidates -= {
        folder for folder in markers.keys() - gits
        if any(git != folder and git.is_relative_to(folder) for git in gits)
    }

    # Shallowest first, so an outer project is kept before anything inside it.
    kept: set[Path] = set()
    for folder in sorted(candidates, key=lambda f: len(f.parts)):
        if not any(parent in kept for parent in folder.parents):
            kept.add(folder)

    members: dict[Path, list[str]] = {folder: [] for folder in kept}
    for file, path in zip(files, path_list):
        for folder in file.parents:
            if folder in kept:
                members[folder].append(path)
                break

    projects = []
    for folder in sorted(kept):
        kinds = [k for k in _KIND_ORDER if k in markers.get(folder, ())]
        if folder in gits:
            kinds.append("git")
        projects.append(Project(folder, tuple(kinds), tuple(members[folder])))
    return projects


def project_of(path: str, projects: Sequence[Project]) -> Project | None:
    """The project a file belongs to, or None."""
    file = Path(path)
    return next((p for p in projects if file.is_relative_to(p.folder)), None)
