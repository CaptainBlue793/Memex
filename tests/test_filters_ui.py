# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_filters_ui.py
#  The search filters: read from session state, so they keep applying while
#  their widgets sit on a closed tab, and the note that says they're on.
# ─────────────────────────────────────────

from datetime import date, datetime

from streamlit.testing.v1 import AppTest

from ui.components import filters_from_state


def test_nothing_chosen_means_no_filter():
    assert not filters_from_state({}).active


def test_filters_come_from_the_widget_keys():
    f = filters_from_state({"filter_extensions": [".md"], "filter_folders": ["C:/notes"],
                            "filter_modified": "Past week"}, today=date(2026, 12, 22))
    assert f.extensions == (".md",) and f.folders == ("C:/notes",)
    assert f.modified_after == datetime(2026, 12, 15).timestamp()


def test_any_time_has_no_date_limit():
    assert filters_from_state({"filter_modified": "Any time"}).modified_after is None


def _note_app(extensions):
    from agents.query_agent import RetrievalFilters
    from ui.components import render_filter_note
    render_filter_note(RetrievalFilters(extensions=tuple(extensions)))


def test_note_only_when_filtering():
    on = AppTest.from_function(_note_app, args=([".md"],), default_timeout=30).run()
    assert any("Filtering · .md" in m.value for m in on.markdown)
    off = AppTest.from_function(_note_app, args=([],), default_timeout=30).run()
    assert not off.markdown
