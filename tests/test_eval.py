# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_eval.py
#  Unit tests for the evaluation metrics (pure functions, no models).
# ─────────────────────────────────────────

import io
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import yaml

from eval import run_eval
from eval.harness import (
    EvalCase,
    aggregate,
    aggregate_by_category,
    dedupe,
    evaluate_case,
    format_report,
    hit_at_k,
    keyword_coverage,
    recall_at_k,
    reciprocal_rank,
    source_cited,
)

# The category vocabulary golden.yaml is allowed to use. A typo'd category would
# otherwise silently create a one-case bucket in the report.
CATEGORIES = {
    "near-duplicate",
    "contrastive",
    "ambiguous",
    "lexical",
    "paraphrase",
    "multi-hop",
    "comparison",
    "distractor",
}


# ── Retrieval metrics ──────────────────────

class TestRetrievalMetrics:

    def test_dedupe_preserves_order(self):
        assert dedupe(["a", "b", "a", "c", "b"]) == ["a", "b", "c"]

    def test_hit_at_k(self):
        assert hit_at_k(["a", "b", "c"], ["b"], k=3) is True
        assert hit_at_k(["a", "b", "c"], ["b"], k=1) is False   # b is at rank 2
        assert hit_at_k(["a", "b"], ["z"], k=2) is False
        assert hit_at_k(["a"], [], k=1) is False                # no expected

    def test_reciprocal_rank(self):
        assert reciprocal_rank(["a", "b", "c"], ["b"]) == 0.5    # rank 2
        assert reciprocal_rank(["x", "y"], ["x"]) == 1.0         # rank 1
        assert reciprocal_rank(["a", "b"], ["z"]) == 0.0         # not found

    def test_recall_at_k(self):
        assert recall_at_k(["a", "b", "c"], ["a", "b"], k=5) == 1.0
        assert recall_at_k(["a", "x", "y"], ["a", "b"], k=5) == 0.5
        assert recall_at_k(["a"], [], k=5) == 0.0


# ── Answer metrics ─────────────────────────

class TestAnswerMetrics:

    def test_keyword_coverage(self):
        assert keyword_coverage("The cosine distance is used.", ["cosine"]) == 1.0
        assert keyword_coverage("Only one term here.", ["one", "missing"]) == 0.5
        assert keyword_coverage("anything", []) == 1.0            # no keywords → trivially covered
        assert keyword_coverage("CASE insensitive MATCH", ["match"]) == 1.0

    def test_source_cited(self):
        assert source_cited(["a.md", "b.md"], ["b.md"]) is True
        assert source_cited(["a.md"], ["b.md"]) is False
        assert source_cited([], ["b.md"]) is False


# ── Scoring + aggregation ──────────────────

class TestScoring:

    def test_evaluate_case_perfect(self):
        case = EvalCase("q", expected_sources=["doc.md"], expected_keywords=["cosine"])
        r = evaluate_case(
            case,
            retrieved_sources=["doc.md", "doc.md", "other.md"],   # dupes collapse
            answer="It uses cosine distance.",
            cited_sources=["doc.md"],
        )
        assert r.hit_at_1 and r.hit_at_3
        assert r.reciprocal_rank == 1.0
        assert r.recall_at_5 == 1.0
        assert r.keyword_coverage == 1.0
        assert r.source_cited is True
        assert r.retrieved_sources == ["doc.md", "other.md"]      # deduped

    def test_evaluate_case_miss(self):
        case = EvalCase("q", expected_sources=["doc.md"], expected_keywords=["cosine"])
        r = evaluate_case(case, ["wrong.md"], "unrelated text", ["wrong.md"])
        assert not r.hit_at_1 and not r.hit_at_3
        assert r.reciprocal_rank == 0.0
        assert r.keyword_coverage == 0.0
        assert r.source_cited is False

    def test_aggregate(self):
        case = EvalCase("q", ["doc.md"], ["k"])
        good = evaluate_case(case, ["doc.md"], "k", ["doc.md"])
        bad = evaluate_case(case, ["x.md"], "nope", ["x.md"])
        agg = aggregate([good, bad])
        assert agg["n_cases"] == 2
        assert agg["hit@1"] == 0.5
        assert agg["mrr"] == 0.5
        assert agg["source_cited_rate"] == 0.5

    def test_aggregate_empty(self):
        assert aggregate([]) == {}


# ── Per-category breakdown ─────────────────

class TestCategoryBreakdown:

    def test_category_defaults_to_general(self):
        assert EvalCase("q", ["doc.md"]).category == "general"

    def test_aggregate_by_category_splits_buckets(self):
        lex = EvalCase("q1", ["a.md"], ["k"], category="lexical")
        para = EvalCase("q2", ["b.md"], ["k"], category="paraphrase")
        results = [
            evaluate_case(lex, ["a.md"], "k", ["a.md"]),          # lexical hit
            evaluate_case(lex, ["z.md", "a.md"], "k", ["a.md"]),  # lexical rank 2
            evaluate_case(para, ["z.md"], "nope", []),            # paraphrase miss
        ]
        by_cat = aggregate_by_category(results)

        assert set(by_cat) == {"lexical", "paraphrase"}
        assert by_cat["lexical"]["n_cases"] == 2
        assert by_cat["lexical"]["hit@1"] == 0.5      # one at rank 1, one at rank 2
        assert by_cat["lexical"]["hit@3"] == 1.0
        assert by_cat["paraphrase"]["n_cases"] == 1
        assert by_cat["paraphrase"]["mrr"] == 0.0

    def test_aggregate_by_category_empty(self):
        assert aggregate_by_category([]) == {}

    def test_category_totals_match_overall(self):
        """Every case lands in exactly one bucket — no double counting, none dropped."""
        cases = [
            EvalCase("q1", ["a.md"], category="lexical"),
            EvalCase("q2", ["b.md"], category="ambiguous"),
            EvalCase("q3", ["c.md"], category="lexical"),
        ]
        results = [evaluate_case(c, ["a.md"], "", []) for c in cases]
        by_cat = aggregate_by_category(results)
        assert sum(a["n_cases"] for a in by_cat.values()) == aggregate(results)["n_cases"]

    def test_report_includes_breakdown_when_categories_differ(self):
        lex = EvalCase("q1", ["a.md"], category="lexical")
        para = EvalCase("q2", ["b.md"], category="paraphrase")
        report = format_report(
            [evaluate_case(lex, ["a.md"], "", []), evaluate_case(para, ["b.md"], "", [])],
            answers_evaluated=False,
        )
        assert "BY CATEGORY" in report
        assert "lexical" in report and "paraphrase" in report

    def test_report_omits_breakdown_for_a_single_category(self):
        """One bucket restates the overall numbers — noise, not signal."""
        case = EvalCase("q", ["a.md"], category="lexical")
        report = format_report([evaluate_case(case, ["a.md"], "", [])],
                               answers_evaluated=False)
        assert "BY CATEGORY" not in report


# ── Golden set + corpus integrity ──────────

EVAL_DIR = Path(__file__).resolve().parents[1] / "eval"


def _golden() -> list[dict]:
    return yaml.safe_load((EVAL_DIR / "golden.yaml").read_text(encoding="utf-8"))


def _corpus_files() -> set[str]:
    return {p.name for p in (EVAL_DIR / "corpus").glob("*.md")}


class TestGoldenSet:

    def test_golden_loads_and_matches_corpus(self):
        golden, corpus_files = _golden(), _corpus_files()

        assert len(golden) >= 30
        for case in golden:
            assert case["question"].strip()
            # every expected source must actually exist in the corpus
            for src in case["expected_sources"]:
                assert src in corpus_files, f"golden references missing corpus file: {src}"

    def test_questions_are_unique(self):
        questions = [c["question"] for c in _golden()]
        assert len(questions) == len(set(questions))

    def test_every_case_has_a_known_category(self):
        for case in _golden():
            assert case["category"] in CATEGORIES, (
                f"unknown category {case['category']!r} on: {case['question']}"
            )

    def test_every_category_is_exercised(self):
        """
        Each category measures a different part of the pipeline. If one empties
        out, the eval silently stops watching that part — lose all the lexical
        cases and a broken BM25 index scores a clean sheet.
        """
        present = {c["category"] for c in _golden()}
        assert present == CATEGORIES, f"unexercised categories: {CATEGORIES - present}"

    def test_multi_source_categories_really_are_multi_source(self):
        """`ambiguous`, `multi-hop` and `comparison` are defined by needing more than one source."""
        for case in _golden():
            if case["category"] in {"ambiguous", "multi-hop", "comparison"}:
                assert len(case["expected_sources"]) > 1, case["question"]
            else:
                assert len(case["expected_sources"]) == 1, case["question"]

    def test_corpus_is_large_enough_to_be_hard(self):
        """
        The point of the corpus is topical crowding. With a handful of unrelated
        documents every question is answerable by topic alone and the metrics
        saturate at 1.0 no matter how retrieval is tuned.
        """
        assert len(_corpus_files()) >= 20

    def test_no_orphan_corpus_files(self):
        """Distractors earn their place by crowding a question that is asked."""
        expected = {src for c in _golden() for src in c["expected_sources"]}
        assert _corpus_files() - expected == set()


# ── The command-line runner ────────────────

class TestRunner:

    @pytest.fixture
    def out(self, tmp_path, monkeypatch):
        """run_eval.main() with retrieval replaced by one canned perfect result."""
        path = tmp_path / "results.json"
        result = evaluate_case(EvalCase("q", ["a.md"], ["x"]), ["a.md"], "x", ["a.md"])
        monkeypatch.setattr(sys, "argv", ["run_eval.py", "--no-answers", "--output", str(path)])
        monkeypatch.setattr(run_eval, "build_index", lambda *a: (None, None, None))
        monkeypatch.setattr(run_eval, "run", lambda *a: [result])
        monkeypatch.setattr("agents.query_agent.QueryAgent", MagicMock())
        monkeypatch.setattr("agents.reranker.ReRanker", MagicMock())
        return path

    def test_report_survives_a_windows_redirect(self, out, monkeypatch):
        """Redirected output on Windows is cp1252, which has no check mark."""
        raw = io.BytesIO()
        monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))
        run_eval.main()
        sys.stdout.flush()
        assert "✓" in raw.getvalue().decode("utf-8")
        assert out.exists()

    def test_results_are_saved_even_if_the_report_fails(self, out, monkeypatch):
        """The run takes minutes; a display problem must not throw it away."""
        monkeypatch.setattr(run_eval, "format_report", MagicMock(side_effect=ValueError))
        with pytest.raises(ValueError):
            run_eval.main()
        assert json.loads(out.read_text(encoding="utf-8"))["aggregate"]["n_cases"] == 1
