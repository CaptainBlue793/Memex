# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  eval/run_eval.py
#  Runs the evaluation harness: indexes the fixture corpus into a temp store,
#  runs each golden question through retrieval (+ optionally the LLM answer),
#  scores it, prints a report, and saves JSON results.
#
#  Usage:
#      python eval/run_eval.py                # full eval (needs Ollama running)
#      python eval/run_eval.py --no-answers   # retrieval metrics only (no LLM)
# ─────────────────────────────────────────

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

# Allow running as `python eval/run_eval.py` from anywhere.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import yaml

from eval.harness import (
    EvalCase,
    aggregate,
    aggregate_by_category,
    evaluate_case,
    format_report,
)


def load_golden(path: str) -> list[EvalCase]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return [
        EvalCase(
            question=d["question"],
            expected_sources=d["expected_sources"],
            expected_keywords=d.get("expected_keywords", []),
            category=d.get("category", "general"),
        )
        for d in data
    ]


def build_index(corpus_dir: str, tmp_dir: str):
    """Index every corpus file into a temp manifest + vector store (with FTS)."""
    from storage.manifest import Manifest
    from storage.vector_store import VectorStore
    from ingestion.chunker import Chunker
    from ingestion.embedder import Embedder
    from ingestion.watcher import index_file

    manifest = Manifest(db_path=Path(tmp_dir) / "manifest.db")
    manifest.init()
    vector_store = VectorStore(chroma_dir=Path(tmp_dir) / "chroma")
    chunker = Chunker()
    embedder = Embedder()

    files = sorted(Path(corpus_dir).glob("*.md"))
    for f in files:
        index_file(f, manifest, vector_store, chunker, embedder, force=True)
    print(f"Indexed {len(files)} corpus files into a temp store.")
    return manifest, vector_store, embedder


def run(cases, query_agent, reranker, summarizer):
    from agents.search import find_passages

    results = []
    for case in cases:
        # The same steps as the app. Splitting a question up needs the LLM, so
        # with --no-answers every question is searched for as a whole.
        questions = summarizer.split_question(case.question) if summarizer else [case.question]
        chunks = find_passages(questions, query_agent, reranker)
        retrieved_sources = [c.file_name for c in chunks]

        answer, cited = "", []
        if summarizer is not None:
            resp = summarizer.answer(case.question, chunks)
            answer, cited = resp.text, resp.sources

        results.append(evaluate_case(case, retrieved_sources, answer, cited))
    return results


def main() -> None:
    here = Path(__file__).parent
    ap = argparse.ArgumentParser(description="Memex RAG evaluation harness")
    ap.add_argument("--golden", default=str(here / "golden.yaml"))
    ap.add_argument("--corpus", default=str(here / "corpus"))
    ap.add_argument("--no-answers", action="store_true",
                    help="skip LLM answer generation — retrieval metrics only (no Ollama needed)")
    ap.add_argument("--output", default=None, help="path to save JSON results")
    args = ap.parse_args()

    # Redirected to a file or pipe, Windows uses a legacy encoding that can't
    # print the report's check marks.
    sys.stdout.reconfigure(encoding="utf-8")

    cases = load_golden(args.golden)
    print(f"Loaded {len(cases)} golden cases.")

    tmp = tempfile.mkdtemp(prefix="memex_eval_")
    manifest, vector_store, embedder = build_index(args.corpus, tmp)

    from agents.query_agent import QueryAgent
    from agents.reranker import ReRanker

    query_agent = QueryAgent(embedder, vector_store, manifest)
    reranker = ReRanker()

    summarizer = None
    if not args.no_answers:
        from agents.summarizer import Summarizer
        summarizer = Summarizer()

    results = run(cases, query_agent, reranker, summarizer)

    # Save before printing: the run takes minutes, so nothing about displaying
    # the report should be able to lose it.
    out = args.output or str(
        here / "results" / f"eval_{time.strftime('%Y%m%d_%H%M%S')}.json"
    )
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "aggregate": aggregate(results),
        "by_category": aggregate_by_category(results),
        "answers_evaluated": summarizer is not None,
        "cases": [
            {
                "question": r.case.question,
                "category": r.case.category,
                "expected_sources": r.case.expected_sources,
                "retrieved_sources": r.retrieved_sources,
                "hit@1": r.hit_at_1,
                "hit@3": r.hit_at_3,
                "reciprocal_rank": round(r.reciprocal_rank, 4),
                "recall@5": round(r.recall_at_5, 4),
                "keyword_coverage": round(r.keyword_coverage, 4),
                "source_cited": r.source_cited,
                "answer": r.answer,
            }
            for r in results
        ],
    }
    Path(out).write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print(format_report(results, answers_evaluated=summarizer is not None))
    print(f"\nSaved results → {out}")


if __name__ == "__main__":
    main()
