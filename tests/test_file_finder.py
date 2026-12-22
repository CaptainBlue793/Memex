# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_file_finder.py
#  Finding files by name: which questions count as "where is this file?",
#  and which files come back.
# ─────────────────────────────────────────

import os
from pathlib import Path

import pytest

from agents.file_finder import FileFinder, parse_file_request
from agents.query_agent import RetrievalFilters
from storage.manifest import Manifest


@pytest.fixture
def make_finder(tmp_path):
    """Finder over an index holding the given paths (relative to /home)."""
    def _make(*paths: str, chunk_count: int = 1) -> FileFinder:
        manifest = Manifest(db_path=tmp_path / "manifest.db")
        manifest.init()
        for path in paths:
            manifest.upsert_file(f"/home/{path}", "h", 1, Path(path).suffix.lower(), chunk_count)
        return FileFinder(manifest)
    return _make


def _found(finder: FileFinder, query: str, filters: RetrievalFilters | None = None) -> list[str]:
    response = finder.find(query, filters)
    return [f.removeprefix("/home/") for f in response.files] if response else []


class TestWhichQuestionsAskForAFile:

    @pytest.mark.parametrize("q", [
        "where is my passport_scan file?",
        "Where's my passport scan?",
        "where did I save the passport scan",
        "find the passport scan pdf",
        "find passport_scan.pdf",
        "can you help me find my passport scan document?",
        "hi, please locate the file called passport scan",
        "do I have a file named passport scan?",
        "which folder is my passport scan in?",
        "where can I find my passport scan?",
        "where is the passport scan file saved on my computer?",
        "passport_scan.pdf",
        "open passport_scan.pdf",
    ])
    def test_names_a_file(self, q):
        request = parse_file_request(q)
        assert request is not None
        assert {"passport", "scan"} <= set(request.terms)
        assert set(request.terms) <= {"passport", "scan", "pdf"}

    @pytest.mark.parametrize("q", [
        "what did I write about Python decorators?",
        "where did I describe the ArxivLens embedding pipeline?",
        "where is Paris?",
        "find my notes on distributed consensus",
        "find the document about consensus",
        "which files import torch?",
        "show me the files where I wrote about Raft",
        "how many documents do I need for the visa?",
        "summarise passport_scan.pdf",
        # Nothing left to look for.
        "where is it?",
        "where is that file?",
        "find my files",
        "where are my pdfs?",
        "",
        "???",
    ])
    def test_asks_something_else(self, q):
        assert parse_file_request(q) is None


class TestMatching:

    @pytest.mark.parametrize("name", [
        "passport_scan.jpg", "Passport Scan.pdf", "PassportScan.pdf",
        "passport-scan-2024.png", "scan_of_passport.pdf", "passportscan.pdf",
        "old_passports_scanned.pdf",
    ])
    def test_ignores_how_the_name_is_written(self, make_finder, name):
        finder = make_finder(f"docs/{name}", "docs/holiday.jpg")
        assert _found(finder, "where is my passport scan?") == [f"docs/{name}"]

    def test_every_word_has_to_match(self, make_finder):
        finder = make_finder("passport.pdf", "scan.pdf")
        assert finder.find("where is my passport scan?") is None

    def test_a_word_inside_another_word_is_not_a_match(self, make_finder):
        finder = make_finder("start.py")
        assert finder.find("where is my art file?") is None

    def test_plural_finds_singular(self, make_finder):
        finder = make_finder("Screenshot 2024.png")
        assert _found(finder, "where are my screenshots?") == ["Screenshot 2024.png"]

    def test_accents_do_not_matter(self, make_finder):
        finder = make_finder("Résumé.docx")
        assert _found(finder, "where is my resume?") == ["Résumé.docx"]

    def test_folder_name_can_narrow_it_down(self, make_finder):
        finder = make_finder("FrameSmith/README.md", "Memex/README.md")
        assert _found(finder, "where is my framesmith readme?") == ["FrameSmith/README.md"]

    def test_folder_name_alone_is_not_a_match(self, make_finder):
        finder = make_finder("FrameSmith/main.py")
        assert finder.find("where is my framesmith file?") is None

    def test_exact_name_returns_only_that_name(self, make_finder):
        finder = make_finder("a/report.pdf", "b/report_final.pdf", "c/Report.pdf")
        assert _found(finder, "find report.pdf") == ["a/report.pdf", "c/Report.pdf"]

    def test_exact_name_prefers_the_longest(self, make_finder):
        finder = make_finder("scan.pdf", "passport scan.pdf")
        assert _found(finder, "find passport scan.pdf") == ["passport scan.pdf"]

    def test_closest_name_comes_first(self, make_finder):
        finder = make_finder("budgeting_tips.md", "my_old_budget_draft.md", "budget.md")
        assert _found(finder, "where is my budget?") == [
            "budget.md", "my_old_budget_draft.md", "budgeting_tips.md",
        ]

    def test_named_kind_comes_first_without_hiding_the_rest(self, make_finder):
        finder = make_finder("cv.docx", "cv_2024.pdf")
        assert _found(finder, "where is my cv pdf?") == ["cv_2024.pdf", "cv.docx"]

    @pytest.mark.parametrize("kind, name", [
        ("spreadsheet", "budget.xlsx"), ("excel file", "budget.xlsx"),
        ("presentation", "budget.pptx"), ("slides", "budget.pptx"),
        ("powerpoint", "budget.pptx"), ("notebook", "budget.ipynb"),
    ])
    def test_office_kinds(self, make_finder, kind, name):
        finder = make_finder("budget.md", "budget.xlsx", "budget.pptx", "budget.ipynb")
        assert _found(finder, f"where is my budget {kind}?")[0] == name

    def test_finds_files_that_hold_no_text(self, make_finder):
        # A photo with no words in it can't be found by content, only by name.
        finder = make_finder("passport.jpg", chunk_count=0)
        assert _found(finder, "where is my passport photo?") == ["passport.jpg"]

    def test_sidebar_filters_apply(self, make_finder):
        finder = make_finder("a/budget.md", "b/budget.pdf")
        filters = RetrievalFilters(extensions=(".pdf",))
        assert _found(finder, "where is my budget?", filters) == ["b/budget.pdf"]


class TestAnswer:

    def test_says_where_the_file_is(self, make_finder):
        response = make_finder("docs/passport_scan.jpg").find("where is my passport scan?")
        assert "1 file" in response.text
        assert "`passport_scan.jpg`" in response.text
        assert f"`{Path('/home/docs')}`" in response.text

    @pytest.mark.parametrize("name, promise", [
        ("planner.pdf", "to open it"), ("planner.py", "in its folder"),
    ])
    def test_only_promises_to_open_what_will_open(self, make_finder, name, promise):
        assert promise in make_finder(name).find("where is my planner?").text

    def test_long_lists_are_cut_and_say_so(self, make_finder):
        finder = make_finder(*(f"p{i}/budget.md" for i in range(14)))
        response = finder.find("where is my budget?")
        assert len(response.files) == 10
        assert "14 files" in response.text

    def test_note_when_an_explicit_name_is_not_found(self, make_finder):
        note = make_finder("a.md").not_found_note("where is my passport_scan file?")
        assert "passport scan" in note

    @pytest.mark.parametrize("q", ["where is my flight leaving from?", "what is raft?"])
    def test_no_note_unless_a_file_was_clearly_meant(self, make_finder, q):
        assert make_finder("a.md").not_found_note(q) == ""


class TestResumeAndCV:
    """A résumé is often saved as a CV, and the other way round."""

    def test_resume_finds_a_cv(self, make_finder):
        finder = make_finder("docs/Palak_CV.pdf", "docs/notes.md")
        assert _found(finder, "Where is my resume file?") == ["docs/Palak_CV.pdf"]

    def test_cv_finds_a_resume(self, make_finder):
        assert _found(make_finder("docs/Résumé 2025.pdf"), "where is my cv?") == ["docs/Résumé 2025.pdf"]

    def test_curriculum_vitae_finds_a_cv(self, make_finder):
        assert _found(make_finder("cv.docx"), "where is my curriculum vitae file") == ["cv.docx"]

    def test_no_resume_is_said_plainly(self, make_finder):
        assert "No file name matches “resume”" in make_finder("a.md").not_found_note(
            "Where is my resume file?")
