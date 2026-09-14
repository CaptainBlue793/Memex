<div align="center">

<img src="images/brain.png" width="96" alt="Memex logo">

# Memex

**Ask questions about your own files, in plain English, entirely on your own machine.**

A local-first RAG system that indexes your documents and answers questions from them —
with citations, and without sending a single byte to the cloud.

<sub>
Python 3.12 · LangGraph · ChromaDB · Ollama · Streamlit · 311 tests passing
</sub>

</div>

<p align="center">
  <img src="images/screenshot-chat.png" width="880" alt="Memex answering a question with inline citations and ranked sources">
</p>

---

## The problem

Your notes, papers, and code are spread across thousands of files. Finding something means
remembering *where* you put it — filename search only works if you already know the name,
and full-text search only works if you remember the exact words you used.

Memex removes that step. Ask *"what loss does CycleGAN use to keep translations faithful?"*
and it answers from your own files, quoting which ones it used.

On the machine it was built for, it indexes **3,050 files → 42,743 chunks in ~15 minutes**
on a single GPU, then answers in seconds.

## How it works

```mermaid
flowchart LR
    A[Your files<br/>md · pdf · docx · code · images] --> B[Watcher]
    B --> C[Parse → Chunk → Embed]
    C --> D[(ChromaDB<br/>1024-dim vectors)]
    C --> E[(SQLite<br/>manifest + FTS5)]

    Q[Your question] --> R{Router}
    R -->|greeting| CH[Direct reply]
    R -->|about the index| M[Index stats]
    R -->|about your files| S[Retrieve]

    D --> S
    E --> S
    S --> RR[Re-rank<br/>cross-encoder]
    RR --> SUM[Answer + citations]
```

**1 · Watch** — a background watcher walks your folders and reacts to changes as they happen.
It prunes 41 junk directories (`AppData`, `node_modules`, `.git`, …), refuses to traverse
credential stores, skips junctions so reparse loops can't hang the scan, and leaves
cloud-only OneDrive placeholders alone rather than silently forcing a download.

**2 · Parse & chunk** — PDFs (`pdfminer.six`), Word docs (`python-docx`), and 22 plain-text
and code formats, split into ~800-character overlapping chunks on natural boundaries.

**OCR** reads what has no text layer: screenshots, photos of whiteboards, and scanned PDFs, via
RapidOCR (PaddleOCR's models on ONNX Runtime — a pip install, no Tesseract binary). PDFs are
judged page by page, so a typed report with scanned signature pages only OCRs the scans.
Icons below 256 px are skipped unread, huge images are downscaled first, and an image yielding
under 12 characters counts as having no text — so a wordless photo can't leak a stray
"letter" into retrieval. A file with no text is still recorded, so it's read once rather than
on every startup. On a 17,000-image profile that averages about 0.2 s per image.

**3 · Embed** — each chunk becomes a 1024-dimensional vector via `BAAI/bge-m3`, running on
the GPU, stored in ChromaDB. A SQLite manifest tracks file hashes so unchanged files are
never re-embedded.

**4 · Retrieve — the part that matters.** Three stages, because one isn't enough:

| Stage | What it does | Why |
|---|---|---|
| **Hybrid search** | Dense vectors *and* BM25 keyword search (SQLite FTS5), fused with Reciprocal Rank Fusion | Embeddings miss exact identifiers — error codes, filenames, function names. Keyword search catches them. |
| **Re-rank** | `BAAI/bge-reranker-v2-m3` cross-encoder re-scores the top 50 → top 8 | Bi-encoders trade accuracy for speed. A cross-encoder reads query and chunk *together*, so it's far more precise — affordable on 50 candidates. |
| **Route** | Classify intent before retrieving at all | "hi" and "how many files do you have?" aren't retrieval questions. Sending them through RAG produces confused answers. |

**5 · Answer** — a local LLM (`qwen3:14b` via Ollama) writes a grounded answer from those 8
chunks with inline numbered citations — `[2]` renders as a chip naming its source file.
Answers stream token-by-token; the last ~6 turns are kept for context, and referential
follow-ups ("what about *it*?") are rewritten into standalone queries before retrieval.
Sidebar filters narrow retrieval by file type, folder, or modified date.

## Analytics

<p align="center">
  <img src="images/screenshot-analytics.png" width="880" alt="Analytics page: index growth, chunks by file type, query latency and retrieval quality">
</p>

A second view in the sidebar charts how the system is doing:

- **Index growth** — chunks over time, and which file types they come from.
- **Query latency** — time to first token and to the finished answer, per question.
- **Retrieval quality** — every saved `eval/run_eval.py` run (Hit@1, MRR) next to the
  re-ranker's confidence in its best chunk for each live question. The first is the real
  measure; the second is only a proxy, since live questions have no answer key — the page
  says so. Eval runs over different golden sets are never joined into one trend line.

The query log behind it stores timings and scores only — never the question or the answer.

## Why local

Everything — embedding, retrieval, re-ranking, generation — runs on your machine. No API
keys, no per-query cost, no third party reading your private documents.

There *is* an optional `LLM_PROVIDER=claude` switch that sends the final generation step
(and therefore the retrieved chunks) to the Anthropic API for higher answer quality.
Retrieval stays local either way, and no re-index is needed to switch. When it's active the
UI footer changes from *"100% local"* to *"answers sent to cloud"* — the privacy claim
should never be quietly wrong.

## Evaluation

RAG quality is easy to fool yourself about. `eval/` measures it against a fixed golden set
so changes are judged by numbers, not vibes:

```bash
python eval/run_eval.py              # retrieval + generated answers
python eval/run_eval.py --no-answers # retrieval only, no LLM needed
```

Metrics: **Hit@1**, **Hit@3**, **MRR**, **Recall@5**, keyword coverage, and source-citation
rate. The harness indexes its corpus into a throwaway store, so it never touches your real
index. Results land in `eval/results/*.json`, making this a regression guard — re-run it
after changing the embedder, `top_k`, `rrf_k`, or chunk size.

**The corpus is built to be hard.** A benchmark of unrelated documents is worthless: every
question is answerable by topic alone and every metric pins at 1.0 no matter what you change.
So the 23 documents are deliberately *crowded* — 4 consensus protocols, 5 documents about
attention, 4 vector stores, 4 Python topics, 3 image-translation models, and two config files
that differ only in their numbers. Answering correctly means ranking within a cluster, not
finding one.

Each of the 42 questions is tagged with the capability it probes, so a regression can be
attributed instead of merely observed:

| Category | What it isolates |
|---|---|
| `near-duplicate` | ranking *within* a topical cluster |
| `contrastive` | one distinguishing detail — paired vs unpaired, exact vs approximate |
| `ambiguous` | several documents legitimately answer; Recall@5 is the real metric |
| `lexical` | exact identifiers (`MEMEX-E402`, `lru_cache`, `PatchGAN`) — the BM25 half |
| `paraphrase` | almost no vocabulary shared with the source — the dense half |
| `multi-hop` | needs two documents, so Recall@5 separates one from both |
| `distractor` | a document sharing a keyword in another sense (attention in psychology) |

On the full pipeline that scores **Hit@1 97.6% · Hit@3 100% · MRR 0.988 · Recall@5 100%**,
with **100% keyword coverage** and **100% expected-source citation** on the generated answers.
Those last two say the LLM stays grounded in what retrieval handed it; the retrieval numbers
are the ones that move when you change the pipeline:

| Config | Hit@1 | MRR | `paraphrase` | `lexical` |
|---|---|---|---|---|
| **full** (hybrid + re-rank) | **97.6%** | **0.988** | 100% | 100% |
| dense only (no BM25) | 97.6% | 0.988 | 100% | 100% |
| no re-ranker | 95.2% | 0.972 | 75% | 100% |
| dense only, no re-ranker | 90.5% | 0.948 | 50% | 86% |

Three things fall out of that, none of which the old 5-document corpus could have shown:

- **The cross-encoder earns its cost.** Paraphrased questions — the ones sharing no vocabulary
  with their source — drop from 100% to 50% Hit@1 without it.
- **BM25 is insurance, not a win at this scale.** Removing it changes nothing while the
  re-ranker is present, and only shows up (lexical 100% → 86%) once the re-ranker is gone. On
  23 documents the dense retriever already surfaces the right chunk; the keyword index is
  there for the 42,743-chunk real index, and this corpus is too small to demonstrate that.
  Stated plainly because the alternative is implying a measurement that wasn't taken.
- **Negation is the live weakness.** The one full-pipeline miss is *"which image translation
  model requires matched training pairs?"* — `cyclegan.md` ranks first because it opens with
  "without needing matched pairs", so it matches every content word while being exactly wrong.
  The re-ranker actively causes this one: without it, the case passes.

## Quickstart

**Prerequisites** — Python 3.10+, [Ollama](https://ollama.com) running locally, and ~14 GB of
disk for models (`qwen3:14b` is 9.3 GB; the embedder and reranker are ~2 GB each). A CUDA GPU
is strongly recommended (`embedding.device: cuda`); set it to `cpu` in `config.yaml` to run
without one, or point `llm.model` at a smaller model like `qwen2.5:7b`.

```bash
# 1. Install
pip install -r requirements.txt

# 2. Pull the answer model
ollama pull qwen3:14b

# 3. Choose what to index — watch.directories in config.yaml defaults to "~"
#    (your home folder); narrow it to e.g. "~/Documents" if you'd rather.
#    Embedding + reranker models download automatically on first run.

# 4. Run
python main.py            # pre-flight checks, then launches the UI
streamlit run ui/app.py   # or skip the checks
```

Open <http://localhost:8501>, pick your models, and click **Launch Index**. The first index
takes a while; after that it's incremental and the watcher keeps it current.

### Configuration

`config.yaml` is the single source of truth — watched directories, exclusions, chunk size,
models, `top_k`/`top_n`, hybrid retrieval, logging, UI. `.env` overrides the values worth
keeping out of version control:

| Variable | Purpose |
|---|---|
| `LLM_PROVIDER` | `ollama` (default) or `claude` |
| `OLLAMA_MODEL` / `EMBED_MODEL` / `RERANKER_MODEL` | Model overrides |
| `ANTHROPIC_API_KEY` | Only needed when `LLM_PROVIDER=claude` |
| `MEMEX_DATA_DIR` · `LOG_LEVEL` | Storage location, log verbosity |

## Project layout

```
ingestion/    watcher · parser · ocr · chunker · embedder
storage/      vector_store (ChromaDB) · manifest (SQLite + FTS5) · schema.sql
agents/       router · query_agent · reranker · summarizer · memory_updater · graph
ui/           Streamlit app · analytics · model setup · components · styles
eval/         harness · golden set · corpus (23 docs) · CLI runner
tests/        311 unit tests
config.yaml   all configuration
main.py       entry point (pre-flight checks → launches UI)
```

## Tests

```bash
pytest tests/ -q
```

311 tests, ~2 minutes. Your real index is never touched — the vector store, manifest, and
eval harness all run against temporary directories, and the watcher's event handlers are
driven with synthetic events against fakes. The embedder tests load the real embedding
model, so the first run needs it present in the HuggingFace cache (or a network connection
to fetch it).

## Design decisions worth calling out

- **Hash-based incremental indexing.** The manifest stores a content hash per file, so
  re-indexing skips anything unchanged. Re-embedding 3,000 files to pick up one edit is the
  obvious naive design and it's unusable in practice.
- **Dimension-change detection.** Switching embedding models changes vector width. Rather
  than fail confusingly at query time, `ensure_dimension()` detects the mismatch, wipes the
  collection, and forces a full re-embed. Because that reset is destructive, a session that
  hasn't chosen models resolves them from `.env`/`config.yaml` — never from a hard-coded
  small default whose vector size would differ from the index's.
- **Vectors deleted before manifest rows.** If the vector delete fails, the manifest row
  stays — leaving a recoverable inconsistency instead of an orphaned vector no record
  points to.
- **Trailing-edge debounce.** Editors emit bursts of modify events while a large file is
  still being written. Acting on the *last* event indexes the settled file, not a partial one.
- **Exclusions apply to deletes, not just writes.** Filtering only the write path meant
  deletes of excluded files still hit the database — and since SQLite's own WAL files live
  next to the index, each write produced another delete event, and the watcher fed itself.
  Both paths are filtered, and `remove_file` no-ops for anything not in the manifest.
- **Secrets are structurally excluded.** `.env`, `*.pem`, `*.key`, `id_rsa*`, `.ssh/`,
  `.aws/` and friends are excluded by both glob and directory pruning. Anything embedded
  into a vector store is retrievable later, so credentials must never enter it.

## Roadmap

- [x] Harder eval corpus — near-duplicate documents, ambiguous questions
- [x] Inline numbered citations
- [x] OCR ingestion for scanned PDFs and images
- [x] Analytics page — index growth, query latency, retrieval quality over time
- [x] UI filters by file type, folder, and date

## The name

From Vannevar Bush's 1945 essay *["As We May Think"](https://www.theatlantic.com/magazine/archive/1945/07/as-we-may-think/303881/)*,
which imagined the **memex**: a desk that stored everything you'd ever read and let you
retrieve it by association rather than by index. It took eighty years and a language model,
but this is roughly that.
