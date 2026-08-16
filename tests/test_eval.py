# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_eval.py
#  Unit tests for the evaluation metrics (pure functions, no models).
# ─────────────────────────────────────────

from pathlib import Path

import yaml

from eval.harness import (
    EvalCase,
    aggregate,
    dedupe,
    evaluate_case,
    hit_at_k,
    keyword_coverage,
    recall_at_k,
    reciprocal_rank,
    source_cited,
)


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


# ── Golden set + corpus integrity ──────────

class TestGoldenSet:

    def test_golden_loads_and_matches_corpus(self):
        eval_dir = Path(__file__).resolve().parents[1] / "eval"
        golden = yaml.safe_load((eval_dir / "golden.yaml").read_text(encoding="utf-8"))
        corpus_files = {p.name for p in (eval_dir / "corpus").glob("*.md")}

        assert len(golden) >= 5
        for case in golden:
            assert case["question"].strip()
            # every expected source must actually exist in the corpus
            for src in case["expected_sources"]:
                assert src in corpus_files, f"golden references missing corpus file: {src}"
