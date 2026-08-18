# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  eval/harness.py
#  Metric functions + scoring for the RAG evaluation harness.
#
#  Two families of metrics:
#    Retrieval — did we surface the right source? (Hit@k, MRR, Recall@k)
#    Answer    — is the generated answer grounded and on-topic? (keyword
#                coverage, and whether the expected source was actually cited)
#
#  All functions here are pure (no models), so they're fast and unit-testable.
# ─────────────────────────────────────────

from dataclasses import dataclass, field


@dataclass
class EvalCase:
    """One golden question and what a good answer should look like."""
    question: str
    expected_sources: list[str]                     # file name(s) that answer it
    expected_keywords: list[str] = field(default_factory=list)
    # Which retrieval capability this question probes — "lexical", "paraphrase",
    # "near-duplicate", … See eval/golden.yaml for the vocabulary. A single
    # aggregate score hides *which* half of hybrid retrieval regressed; the
    # per-category breakdown is what makes a drop actionable.
    category: str = "general"


@dataclass
class CaseResult:
    """Scored outcome for a single EvalCase."""
    case: EvalCase
    retrieved_sources: list[str]                    # deduped, rank order
    answer: str
    cited_sources: list[str]
    hit_at_1: bool
    hit_at_3: bool
    reciprocal_rank: float
    recall_at_5: float
    keyword_coverage: float
    source_cited: bool


# ── Retrieval metrics ──────────────────────

def dedupe(items: list[str]) -> list[str]:
    """Unique items, first-seen order (chunks from one file collapse to it)."""
    seen: set[str] = set()
    out: list[str] = []
    for x in items:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def hit_at_k(retrieved: list[str], expected: list[str], k: int) -> bool:
    """True if any expected source appears in the top-k retrieved."""
    if not expected:
        return False
    exp = set(expected)
    return any(s in exp for s in retrieved[:k])


def reciprocal_rank(retrieved: list[str], expected: list[str]) -> float:
    """1 / rank of the first relevant source (0 if none retrieved)."""
    exp = set(expected)
    for rank, source in enumerate(retrieved, start=1):
        if source in exp:
            return 1.0 / rank
    return 0.0


def recall_at_k(retrieved: list[str], expected: list[str], k: int) -> float:
    """Fraction of expected sources found in the top-k retrieved."""
    if not expected:
        return 0.0
    exp = set(expected)
    found = exp & set(retrieved[:k])
    return len(found) / len(exp)


# ── Answer metrics ─────────────────────────

def keyword_coverage(answer: str, keywords: list[str]) -> float:
    """Fraction of expected keywords present in the answer (case-insensitive)."""
    if not keywords:
        return 1.0
    text = answer.lower()
    hits = sum(1 for kw in keywords if kw.lower() in text)
    return hits / len(keywords)


def source_cited(cited: list[str], expected: list[str]) -> bool:
    """True if the answer cited at least one expected source."""
    if not expected:
        return False
    return bool(set(cited) & set(expected))


# ── Scoring + aggregation ──────────────────

def evaluate_case(
    case: EvalCase,
    retrieved_sources: list[str],
    answer: str,
    cited_sources: list[str],
) -> CaseResult:
    retrieved = dedupe(retrieved_sources)
    return CaseResult(
        case=case,
        retrieved_sources=retrieved,
        answer=answer,
        cited_sources=cited_sources,
        hit_at_1=hit_at_k(retrieved, case.expected_sources, 1),
        hit_at_3=hit_at_k(retrieved, case.expected_sources, 3),
        reciprocal_rank=reciprocal_rank(retrieved, case.expected_sources),
        recall_at_5=recall_at_k(retrieved, case.expected_sources, 5),
        keyword_coverage=keyword_coverage(answer, case.expected_keywords),
        source_cited=source_cited(cited_sources, case.expected_sources),
    )


def aggregate(results: list[CaseResult]) -> dict:
    """Mean of each metric across all cases."""
    n = len(results)
    if n == 0:
        return {}

    def mean(fn) -> float:
        return sum(fn(r) for r in results) / n

    return {
        "n_cases": n,
        "hit@1": mean(lambda r: 1.0 if r.hit_at_1 else 0.0),
        "hit@3": mean(lambda r: 1.0 if r.hit_at_3 else 0.0),
        "mrr": mean(lambda r: r.reciprocal_rank),
        "recall@5": mean(lambda r: r.recall_at_5),
        "keyword_coverage": mean(lambda r: r.keyword_coverage),
        "source_cited_rate": mean(lambda r: 1.0 if r.source_cited else 0.0),
    }


def aggregate_by_category(results: list[CaseResult]) -> dict[str, dict]:
    """
    `aggregate()` per question category, so a drop can be attributed.

    Hit@1 falling while lexical questions stay perfect points at the dense
    retriever or the reranker; lexical alone collapsing points at the BM25
    index. One overall number can't distinguish those.

    Buckets come back in first-appearance order (`format_report` sorts them for
    display), and every case lands in exactly one, so the bucket sizes always
    sum to the overall `n_cases`.
    """
    buckets: dict[str, list[CaseResult]] = {}
    for r in results:
        buckets.setdefault(r.case.category, []).append(r)
    return {name: aggregate(rs) for name, rs in buckets.items()}


def format_report(results: list[CaseResult], answers_evaluated: bool = True) -> str:
    """Human-readable per-case table + aggregate summary."""
    agg = aggregate(results)
    lines = ["", "=" * 72, "  MEMEX RAG EVALUATION", "=" * 72, ""]

    for i, r in enumerate(results, start=1):
        ok = "✓" if r.hit_at_1 else ("~" if r.hit_at_3 else "✗")
        lines.append(f"[{ok}] Q{i} ({r.case.category}): {r.case.question}")
        lines.append(f"      expected: {r.case.expected_sources}")
        lines.append(
            f"      retrieved: {r.retrieved_sources[:5]}  "
            f"(RR={r.reciprocal_rank:.2f})"
        )
        if answers_evaluated:
            lines.append(
                f"      answer: keyword_cov={r.keyword_coverage:.0%}  "
                f"cited_expected_source={'yes' if r.source_cited else 'no'}"
            )
        lines.append("")

    by_cat = aggregate_by_category(results)
    if len(by_cat) > 1:
        lines.append("-" * 72)
        lines.append("  BY CATEGORY")
        lines.append(f"    {'':16s} {'n':>3s}  {'Hit@1':>6s} {'Hit@3':>6s} "
                     f"{'MRR':>6s} {'Rec@5':>6s}")
        for name, a in sorted(by_cat.items()):
            lines.append(
                f"    {name:16s} {a['n_cases']:>3d}  "
                f"{a['hit@1']:>6.0%} {a['hit@3']:>6.0%} "
                f"{a['mrr']:>6.3f} {a['recall@5']:>6.0%}"
            )
        lines.append("")

    lines.append("-" * 72)
    lines.append("  RETRIEVAL")
    lines.append(f"    Hit@1     : {agg['hit@1']:.1%}")
    lines.append(f"    Hit@3     : {agg['hit@3']:.1%}")
    lines.append(f"    MRR       : {agg['mrr']:.3f}")
    lines.append(f"    Recall@5  : {agg['recall@5']:.1%}")
    if answers_evaluated:
        lines.append("  ANSWER")
        lines.append(f"    Keyword coverage    : {agg['keyword_coverage']:.1%}")
        lines.append(f"    Expected source cited: {agg['source_cited_rate']:.1%}")
    lines.append(f"  ({agg['n_cases']} cases)")
    lines.append("=" * 72)
    return "\n".join(lines)
