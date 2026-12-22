# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_projects.py
#  Which folders count as projects: a project file or a git repository,
#  nested folders belong to the outer project, a watched root never counts.
# ─────────────────────────────────────────

import time
from pathlib import Path

from agents.projects import find_projects, project_of


def _projects(paths, roots=("/home",), git=()):
    gits = {Path(f"/home/{g}") for g in git}
    return find_projects([str(Path(f"/home/{p}")) for p in paths], roots, lambda d: d in gits)


def test_a_project_file_makes_a_project():
    [p] = _projects(["code/memex/pyproject.toml", "code/memex/app.py"])
    assert p.folder == Path("/home/code/memex") and p.kinds == ("Python",)
    assert {Path(f) for f in p.files} == {Path("/home/code/memex/pyproject.toml"),
                                          Path("/home/code/memex/app.py")}


def test_git_alone_makes_a_project():
    [p] = _projects(["site/index.html"], git=["site"])
    assert p.kinds == ("git",)


def test_kinds_are_deduped_with_git_last():
    [p] = _projects(["m/requirements.txt", "m/setup.py", "m/package.json"], git=["m"])
    assert p.kinds == ("Python", "Node", "git")


def test_a_readme_alone_is_not_a_project():
    assert _projects(["notes/README.md", "notes/a.md"]) == []


def test_nested_projects_belong_to_the_outer_one():
    ps = _projects(["memex/pyproject.toml", "memex/docs/diagrams/package.json"])
    assert [p.folder for p in ps] == [Path("/home/memex")] and ps[0].kinds == ("Python",)


def test_a_watched_root_is_never_a_project():
    ps = _projects(["package.json", "memex/pyproject.toml", "site/x.html"], git=["", "site"])
    assert {p.folder.name for p in ps} == {"memex", "site"}


def test_nothing_above_a_root_is_checked_for_git():
    checked = []
    find_projects([str(Path("/home/a/b.txt"))], ["/home"], lambda d: checked.append(d) or False)
    assert checked and all(d != Path("/home") and d.is_relative_to(Path("/home")) for d in checked)


def test_project_of():
    ps = _projects(["memex/pyproject.toml", "loose/x.md"])
    assert project_of(str(Path("/home/memex/ui/app.py")), ps).folder.name == "memex"
    assert project_of(str(Path("/home/loose/x.md")), ps) is None


def test_thousands_of_files_take_well_under_a_second():
    paths = [str(Path(f"/home/p{i % 500}/sub/f{i}.py")) for i in range(5000)]
    started = time.perf_counter()
    find_projects(paths, ["/home"], lambda d: False)
    assert time.perf_counter() - started < 0.5


def test_a_marker_folder_holding_git_repos_is_not_a_project():
    ps = _projects(["desk/package.json", "desk/dev/a/pyproject.toml", "desk/dev/b/package.json",
                    "desk/dev/c/x.py"], git=["desk/dev/c"])
    assert {p.folder.name for p in ps} == {"a", "b", "c"}
