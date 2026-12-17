# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_sources_ui.py
#  The clickable source files under an answer, and the ranked source list.
# ─────────────────────────────────────────

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from agents.query_agent import RetrievedChunk
from agents.summarizer import SummarizerResponse
from ui import components
from ui.components import file_labels, source_rows


def _chunk(path: str, text: str = "text") -> RetrievedChunk:
    return RetrievedChunk(
        id=path, text=text, file_path=path, file_name=Path(path).name,
        extension=Path(path).suffix, chunk_index=0, char_count=len(text), distance=0.1,
    )


def _chips_app(files):
    from ui.components import render_source_chips
    render_source_chips(files, key="msg0")


def _chips(files) -> AppTest:
    return AppTest.from_function(_chips_app, args=(files,), default_timeout=30).run()


class TestResponseFiles:

    def test_one_entry_per_file_not_per_name(self):
        chunks = [_chunk("/a/README.md"), _chunk("/b/README.md"), _chunk("/a/README.md")]
        response = SummarizerResponse(text="x", sources=["README.md"], chunks=chunks)
        assert response.files == ["/a/README.md", "/b/README.md"]

    def test_found_files_need_no_chunks(self):
        assert SummarizerResponse(text="x", sources=[], files=["/a/b.md"]).files == ["/a/b.md"]


class TestLabels:

    def test_plain_names(self):
        assert file_labels(["/a/x.md", "/a/y.md"]) == ["x.md", "y.md"]

    def test_same_name_gets_its_folder(self):
        assert file_labels(["/a/README.md", "/b/README.md", "/b/y.md"]) == [
            "a/README.md", "b/README.md", "y.md",
        ]


class TestOpenButtons:

    def test_one_button_per_file(self):
        app = _chips(["/a/x.pdf", "/a/y.pdf"])
        assert not app.exception
        assert len(app.button) == 2

    def test_name_is_not_read_as_markdown(self):
        # Unescaped, "__init__.py" shows up as a bold "init.py".
        assert r"\_\_init\_\_" in _chips(["/a/__init__.py"]).button[0].label

    @pytest.mark.parametrize("opened, message", [
        (True, "Opened"), (False, "folder"),
    ])
    def test_click_opens_that_file(self, monkeypatch, opened, message):
        calls = []
        monkeypatch.setattr(
            components, "open_file", lambda path: calls.append(path) or opened
        )
        app = _chips(["/a/x.pdf", "/a/y.pdf"])
        app.button[1].click().run()
        assert calls == ["/a/y.pdf"]
        assert message in app.toast[0].value

    @pytest.mark.parametrize("error", [FileNotFoundError("x"), OSError("no program")])
    def test_failure_is_explained(self, monkeypatch, error):
        def _fail(path):
            raise error
        monkeypatch.setattr(components, "open_file", _fail)
        app = _chips(["/a/x.pdf"])
        app.button[0].click().run()
        assert not app.exception
        assert r"x\.pdf" in app.toast[0].value     # escaped: toasts are markdown


class TestSourceRows:

    def test_row_shows_the_folder(self):
        assert str(Path("/docs/trips")) in source_rows([_chunk("/docs/trips/plan.md")])

    def test_passage_with_blank_lines_stays_inside_the_row(self):
        # A blank line ends an HTML block in markdown, spilling the rest of the
        # list onto the page as text.
        assert "\n" not in source_rows([_chunk("/docs/a.py", "def a():\n\n    return 1\n")])

    def test_file_names_cannot_inject_html(self):
        html = source_rows([_chunk("/docs/<img src=x>.md")])
        assert "<img" not in html
