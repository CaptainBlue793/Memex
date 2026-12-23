# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_analytics.py
#  Data shaping and chart specs for ui/analytics.py,
#  and the css_token bridge in ui/styles.py.
# ─────────────────────────────────────────

import json

import pandas as pd
import pytest

from ui import analytics, styles
from ui.styles import css_token
from utils.palette import palette


def _query(intent="content", latency=2.0, first=0.5, score=0.8, at="2026-09-10T08:00:00+00:00"):
    return {
        "id": 1, "asked_at": at, "intent": intent, "latency_s": latency,
        "first_token_s": first, "retrieval_s": 0.3, "chunks_used": 8,
        "top_score": score, "filtered": 0, "model": "qwen3:14b",
    }


# ── css_token ──────────────────────────────

class TestCssToken:

    def test_css_token_follows_the_injected_mode(self, monkeypatch):
        # Charts must use the same mode as the page's CSS, never the other one.
        monkeypatch.setattr(styles.st, "markdown", lambda *a, **k: None)
        styles.inject_css("dark")
        assert css_token("bg") == "#0B1220"
        styles.inject_css("light")
        assert css_token("bg") == "#F8FAFC"
        assert css_token("bg", "dark") == "#0B1220"

    def test_unknown_token_raises(self):
        with pytest.raises(KeyError):
            css_token("no-such-token")

    def test_every_token_the_charts_use_exists(self):
        for name in ("series-1", "series-2", "text-muted", "text-dim", "border", "border-strong", "bg"):
            assert name in palette("light")
            css_token(name)


# ── Data shaping ───────────────────────────

class TestFrames:

    def test_growth_running_totals(self):
        df = analytics.growth_frame([
            {"day": "2026-09-01", "files": 2, "chunks": 10},
            {"day": "2026-09-04", "files": 3, "chunks": 5},
        ])
        assert df["total_files"].tolist() == [2, 5]
        assert df["total_chunks"].tolist() == [10, 15]
        assert pd.api.types.is_datetime64_any_dtype(df["day"])

    def test_growth_empty(self):
        assert analytics.growth_frame([]).empty

    def test_composition_folds_the_long_tail(self):
        rows = [{"extension": f".e{i}", "files": 1, "chunks": 10 - i, "bytes": 1} for i in range(10)]
        df = analytics.composition_frame(rows, top=3)
        assert len(df) == 4
        assert df.iloc[-1]["extension"] == "Other (7 Types)"
        assert df.iloc[-1]["chunks"] == sum(10 - i for i in range(3, 10))

    def test_composition_short_list_untouched(self):
        rows = [{"extension": ".md", "files": 1, "chunks": 1, "bytes": 1}]
        assert analytics.composition_frame(rows).to_dict("records") == rows

    def test_query_frame_keeps_only_content_questions(self):
        df = analytics.query_frame([
            _query(), _query(intent="chitchat", latency=0.01), _query(intent="meta"), _query(),
        ])
        assert df["n"].tolist() == [1, 2]
        assert set(df["intent"]) == {"content"}

    def test_query_frame_empty_log_still_has_columns(self):
        df = analytics.query_frame([])
        assert df.empty
        assert {"n", "latency_s", "top_score"} <= set(df.columns)

    def test_query_frame_converts_to_naive_local_time(self):
        df = analytics.query_frame([_query()])
        assert df["asked_at"].dt.tz is None

    def test_latency_summary(self):
        df = analytics.query_frame([_query(latency=float(s), first=None if s == 1 else 0.4)
                                    for s in range(1, 11)])
        summary = analytics.latency_summary(df)
        assert summary["count"] == 10
        assert summary["p50"] == pytest.approx(5.5)
        assert summary["p90"] == pytest.approx(9.1)
        assert summary["first_token_p50"] == pytest.approx(0.4)

    def test_latency_summary_empty(self):
        assert analytics.latency_summary(analytics.query_frame([]))["p50"] is None


class TestEvalHistory:

    def _write(self, directory, name, aggregate):
        (directory / name).write_text(json.dumps({"aggregate": aggregate}), encoding="utf-8")

    def test_loads_runs_in_time_order(self, tmp_path):
        self._write(tmp_path, "eval_20260818_202300.json", {"n_cases": 42, "hit@1": 0.976, "mrr": 0.988})
        self._write(tmp_path, "eval_20260705_194117.json", {"n_cases": 8, "hit@1": 1.0, "mrr": 1.0})
        df = analytics.load_eval_history(tmp_path)
        assert df["n_cases"].tolist() == [8, 42]
        assert df["run_at"].iloc[0] == pd.Timestamp("2026-07-05 19:41:17")

    def test_skips_unparseable_files(self, tmp_path):
        self._write(tmp_path, "eval_20260818_202300.json", {"n_cases": 42, "hit@1": 0.9, "mrr": 0.9})
        self._write(tmp_path, "eval_badname.json", {"n_cases": 1, "hit@1": 1, "mrr": 1})
        self._write(tmp_path, "eval_20260101_000000.json", {"hit@1": 1})          # missing keys
        (tmp_path / "eval_20260102_000000.json").write_text("{truncated", encoding="utf-8")
        assert len(analytics.load_eval_history(tmp_path)) == 1

    def test_missing_directory_is_empty(self, tmp_path):
        assert analytics.load_eval_history(tmp_path / "nope").empty


# ── Chart specs ────────────────────────────

class TestCharts:
    """Serialising to a Vega-Lite dict validates each spec against the schema."""

    def test_growth(self):
        df = analytics.growth_frame([{"day": "2026-09-01", "files": 2, "chunks": 10}])
        analytics._growth_chart(df).to_dict()

    @pytest.mark.parametrize("days, dots", [(1, 1), (3, 0)])
    def test_growth_shows_a_dot_while_there_is_only_one_day(self, days, dots):
        """A line needs two points, so a new index would show an empty chart."""
        df = analytics.growth_frame(
            [{"day": f"2026-09-0{d + 1}", "files": 2, "chunks": 10} for d in range(days)]
        )
        layers = analytics._growth_chart(df).to_dict()["layer"]
        visible = [m for m in (layer["mark"] for layer in layers)
                   if m["type"] == "point" and m.get("opacity", 1) > 0]
        assert len(visible) == dots

    def test_composition(self):
        df = analytics.composition_frame([{"extension": ".md", "files": 1, "chunks": 1, "bytes": 1}])
        spec = analytics._composition_chart(df).to_dict()
        assert spec["mark"]["cornerRadiusEnd"] == 4

    def test_latency_uses_both_series_colours(self):
        df = analytics.query_frame([_query(), _query(latency=3.0)])
        spec = json.dumps(analytics._latency_chart(df).to_dict())
        assert css_token("series-1") in spec and css_token("series-2") in spec

    def test_latency_leaves_room_for_the_labels_at_the_line_ends(self):
        df = analytics.query_frame([_query(), _query(latency=3.0)])
        assert analytics._latency_chart(df).to_dict()["padding"]["right"] > 0

    def test_eval(self):
        df = pd.DataFrame([{"run_at": pd.Timestamp("2026-08-18"), "n_cases": 42, "hit@1": 0.97, "mrr": 0.98}])
        analytics._eval_chart(df).to_dict()

    def test_score(self):
        analytics._score_chart(analytics.query_frame([_query(), _query(score=None)])).to_dict()
