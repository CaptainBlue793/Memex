<div align="center">

<img src="images/brain.png" width="96" alt="Memex logo">

# Memex

**Ask questions about your own files, in plain English, entirely on your own machine.**

A local-first RAG system that indexes your documents and answers questions from them —
with citations, and without sending a single byte to the cloud.

<sub>
Python 3.12 · LangGraph · ChromaDB · Ollama · Streamlit · 618 tests passing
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

On the machine it was built for (RTX 5070 Ti, 16 GB), it indexed **3,050 files → 42,743 chunks
in ~15 minutes**, not counting images, which OCR reads at about 0.2 s each. Answers take
**4–7 seconds** ([Performance](#performance)).

## How it works

```mermaid
flowchart LR
    A[Your files<br/>md · pdf · Office · code · images] --> B[Watcher]
    B --> C[Parse → Chunk → Embed]
    C --> D[(ChromaDB<br/>1024-dim vectors)]
    C --> E[(SQLite<br/>manifest + FTS5)]

    Q[Your question] --> R{Is the whole message<br/>small talk, or about<br/>the index?}
    R -->|small talk| CH[Instant reply]
    R -->|about the index| M[Index stats]
    R -->|anything else| F{Asks for a file,<br/>and a name matches?}
    F -->|yes| FL[List of files<br/>click to open]
    F -->|no| S[Retrieve]

    D --> S
    E --> S
    E --> F
    S -->|top 50| RR[Re-rank<br/>cross-encoder]
    RR -->|best 8| SUM[Local LLM<br/>answer + citations]
```

**1 · Watch** — a background watcher walks your folders and reacts to changes as they happen.
It prunes 41 junk directories (`AppData`, `node_modules`, `.git`, …), refuses to traverse
credential stores, skips junctions so reparse loops can't hang the scan, and leaves
cloud-only OneDrive placeholders alone rather than silently forcing a download.

Indexing runs **in the background**, with its progress in the sidebar, so you can ask questions
while it's still reading. Text comes before images (OCR is far slower) and newest files first, and
it pauses while an answer is being written. Closing Memex part-way is safe: the next start carries
on, and redoes any file that was only half saved.

**2 · Parse & chunk** — PDFs (`pdfminer.six`), Word docs (`python-docx`), PowerPoint
(`python-pptx`), Excel (`openpyxl`), Jupyter notebooks, and 22 plain-text and code formats, split into ~800-character overlapping chunks on natural boundaries.

Some of those need care to stay useful once they're cut into chunks:

- **Excel:** every row repeats its column names and, if there are several, its sheet's name. "900"
  alone says nothing; "2023: Category: Rent | Monthly cost: 900" does. Up to 5,000 rows per sheet
  and about a million characters per workbook are read.
- **PowerPoint:** slides are numbered, with their tables, SmartArt and speaker notes.
- **Notebooks:** notes, code and text results, without the JSON and images around them.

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
| **Hybrid search** | Dense vectors *and* BM25 keyword search (SQLite FTS5), fused with Reciprocal Rank Fusion | Embeddings miss exact identifiers — error codes, function names. Keyword search catches them. |
| **Re-rank** | `BAAI/bge-reranker-v2-m3` cross-encoder re-scores the top 50 → top 8 | Bi-encoders trade accuracy for speed. A cross-encoder reads query and chunk *together*, so it's far more precise — affordable on 50 candidates. |
| **Route** | Runs first: decides whether to retrieve at all | "hi" and "how many files do you have?" aren't retrieval questions. Sending them through RAG produces confused answers. |

The router only gives a canned reply when the **whole** message is small talk or about the index.
Anything left over goes to retrieval, so "great, thanks" is thanks but "great expectations
summary" is a search. A needless search costs seconds; a wrong canned reply loses the question.

**Questions that ask about several things** ("rent in 2023 and in 2024?") get one search per thing.
Searched for as a whole, the best passages can all be about one of them, and the answer then says
the other is missing. If the wording suggests it ("and", "vs", "compare", …), the LLM first splits
the question, in about 0.4 s. The parts, the whole question and its keyword matches then take turns
supplying 12 passages. On 12 such questions over spreadsheets and notes, asked three times each, all
36 answers were right.

**5 · Answer** — a local LLM (`qwen3:14b` via Ollama) writes a grounded answer from those
chunks with inline numbered citations — `[2]` renders as a chip naming its source file.
Answers stream token-by-token; the last ~6 turns are kept for context, and referential
follow-ups ("what about *it*?") are rewritten into standalone queries before retrieval.
Sidebar filters narrow retrieval by file type, folder, or modified date.

**Finding a file by name.** "Where is my passport_scan file?" is answered from the file names,
in under a second and without the LLM. Upper case, accents, spaces, `_` and `-` don't matter, and
a folder name can narrow it down ("where is the FrameSmith readme file?"). This also finds files
with no text in them, such as a wordless photo. If no name matches, the question goes to
retrieval as usual.

**Click a source to open it.** Documents, images and web pages open in their usual program. Code
and config files are only shown in their folder, because on Windows "opening" a `.py` or `.js`
file runs it. The list of types that open is `OPENABLE` in `utils/open_file.py`.

### What happens when you ask

```mermaid
sequenceDiagram
    actor You
    participant UI as Streamlit UI
    participant R as Router
    participant S as Search (ChromaDB + FTS5)
    participant X as Re-ranker
    participant L as Local LLM (Ollama)

    You->>UI: "What about its licence?"
    UI->>R: Classify
    R-->>UI: Content question, no file name matches
    opt Short or refers back ("it", "that")
        UI->>L: Reword as a standalone query (no thinking)
        L-->>UI: "What licence does Qdrant use?"
    end
    opt Asks about several things ("and", "vs")
        UI->>L: Split into single questions, each searched for (no thinking)
    end
    UI->>S: Meaning + keyword search
    S->>X: Top 50 passages
    X->>L: Best 8 passages + recent chat
    Note over L: Thinks silently first
    L-->>You: Answer streams in, with citations
    UI->>UI: Log timings and scores, never the text
```

### What happens when you open it

```mermaid
flowchart TD
    O[Open or refresh Memex] --> A{Models chosen before,<br/>and ready to use?}
    A -->|no| SET[Setup<br/>starts on the models in use]
    A -->|yes| B{Index launched<br/>before?}
    B -->|no| RDY[Ready to index<br/>waits for your click]
    B -->|yes| UPD[Chat opens<br/>index catches up in the background]
    SET -->|Launch Index| UPD
    RDY -->|Launch Index| UPD
    UPD --> CHAT[Up to date, with the watcher running]
    CHAT -->|Change models| SET
```

## Performance

Measured in December 2026 on an RTX 5070 Ti (16 GB) with `qwen3:14b`: eight questions asked in
the app, which had this repository indexed (82 files, 733 chunks). A larger index adds search
time, not thinking or writing time.

| Step | Median | Range |
|---|---|---|
| Search and re-rank | 0.3 s | 0.2–0.6 s |
| First word appears | 4.1 s | 3.2–4.7 s |
| **Finished answer** | **6.0 s** | 4.2–6.8 s |

Most of the wait before the first word is the model thinking. The first question after a pause
takes a few seconds longer, while Ollama loads the model.

Everything runs on one GPU, so **fitting in its memory is what keeps answers fast**. If any part
spills over, it slows down sharply:

| | Doesn't fit | Fits (now) | How |
|---|---|---|---|
| LLM memory | 16.4 GB | 11.2 GB | `llm.num_ctx: 12288` |
| LLM writing speed | 10 tokens/s | 78 tokens/s | same |
| Search models' peak memory | 6.1 GB | 3.1 GB | half precision |
| Re-ranking 50 passages, LLM already loaded | over 60 s | 0.2–0.3 s | same |
| Finished answer (four sample questions) | 38–76 s | 5–9 s | `llm.num_ctx: 12288` |

With a smaller GPU, pick a smaller `llm.model` or lower `num_ctx`.

## Analytics

<p align="center">
  <img src="images/screenshot-analytics.png" width="880" alt="Analytics page: index growth, chunks by file type, query latency and retrieval quality">
</p>

<p align="center"><sub>A one-day-old index of this repository, so the growth chart is still a single dot. The first answer includes loading the model.</sub></p>

A second view in the sidebar charts how the system is doing:

- **Index growth** — chunks over time, and which file types they come from.
- **Query latency** — time to first token and to the finished answer, per question.
- **Retrieval quality** — every saved `eval/run_eval.py` run (Hit@1, MRR) next to the
  re-ranker's confidence in its best chunk for each live question. The first is the real
  measure; the second is only a proxy, since live questions have no answer key — the page
  says so. Eval runs over different golden sets are never joined into one trend line.

The query log behind it stores timings and scores only — never the question or the answer.
(Your chats are saved, but separately: see [Saved chats](#saved-chats).)

## Saved chats

Every finished answer is saved with its sources, so a refresh or restart brings back your latest
chat. The sidebar lists the rest, and **New chat** starts over without the earlier questions as
context.

They live in `data/chats.db`, on your computer only and not encrypted, like the index itself.
**Delete this chat** removes one for good: its text is overwritten, not just hidden, and questions
are never written to the log file. The file is separate from the index, so deleting
`data/manifest.db` and `data/chroma` to rebuild the index doesn't touch your chats.

## Why local

Everything — embedding, retrieval, re-ranking, generation — runs on your machine. No API
keys, no per-query cost, no third party reading your private documents.

**Only this computer can open it.** The UI has no login, so it only accepts connections from the
machine it runs on (`server.address` in `.streamlit/config.toml`). `main.py` and `memex.bat` take
care of that; if you run `streamlit run` yourself, do it from the project folder so the setting is
picked up. Ollama has its own network setting, separate from Memex's, worth checking too.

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

Each of the 45 questions is tagged with the capability it probes, so a regression can be
attributed instead of merely observed:

| Category | What it isolates |
|---|---|
| `near-duplicate` | ranking *within* a topical cluster |
| `contrastive` | one distinguishing detail — paired vs unpaired, exact vs approximate |
| `ambiguous` | several documents legitimately answer; Recall@5 is the real metric |
| `lexical` | exact identifiers (`MEMEX-E402`, `lru_cache`, `PatchGAN`) — the BM25 half |
| `paraphrase` | almost no vocabulary shared with the source — the dense half |
| `multi-hop` | needs two documents, so Recall@5 separates one from both |
| `comparison` | the same thing about two subjects, each in its own document |
| `distractor` | a document sharing a keyword in another sense (attention in psychology) |

On the full pipeline that scores **Hit@1 97.8% · Hit@3 100% · MRR 0.989 · Recall@5 100%**,
with **100% keyword coverage** and **100% expected-source citation** on the generated answers
(`llm.think: true`, the default; `false` answers a little faster but drops to 95.2%, including one
plainly wrong answer).
Those last two say the LLM stays grounded in what retrieval handed it; the retrieval numbers
are the ones that move when you change the pipeline (measured on the 42 questions from before
the `comparison` ones were added, as was the `think: false` score):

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
takes a while, but you can ask questions meanwhile; after that it's incremental and the watcher
keeps it current. Memex remembers
your models, so later visits open straight into the chat; use **Change models** to switch.

### Configuration

`config.yaml` is the single source of truth — watched directories, exclusions, chunk size,
models, `top_k`/`top_n`, hybrid retrieval, logging, UI. `.env` overrides the values worth
keeping out of version control:

| Variable | Purpose |
|---|---|
| `LLM_PROVIDER` | `ollama` (default) or `claude` |
| `OLLAMA_MODEL` / `EMBED_MODEL` / `RERANKER_MODEL` | Model overrides (setup saves the first two here) |
| `OLLAMA_HOST` | Where Ollama runs (default `http://localhost:11434`) |
| `ANTHROPIC_API_KEY` · `CLAUDE_MODEL` | Only used when `LLM_PROVIDER=claude` |
| `LOG_LEVEL` | Log verbosity |

Two `llm` settings in `config.yaml` decide how fast answers are:

| Setting | Default | Effect |
|---|---|---|
| `num_ctx` | `12288` | Tokens the model can hold. Too high and it no longer fits on the GPU, which is several times slower |
| `think` | `true` | Reason silently before answering. `false` is faster but less accurate |

## Project layout

```
ingestion/    watcher · background · parser · ocr · chunker · embedder
storage/      vector_store (ChromaDB) · manifest (SQLite + FTS5) · chat_store · schema.sql
agents/       router · file_finder · query_agent · reranker · search · summarizer · ollama_llm · memory_updater · graph
ui/           Streamlit app · analytics · model setup · components · styles
eval/         harness · golden set · corpus (23 docs) · CLI runner
tests/        618 unit tests
config.yaml   all configuration
main.py       entry point (pre-flight checks → launches UI)
```

## Tests

```bash
pytest tests/ -q
```

618 tests, about 2 minutes. Your real index is never touched — the vector store, manifest, and
eval harness all run against temporary directories, and the watcher's event handlers are
driven with synthetic events against fakes. The embedder tests load the real embedding
model, so the first run needs it present in the HuggingFace cache (or a network connection
to fetch it).

## Design decisions worth calling out

- **The context window is capped.** Left alone, Ollama reserves room for qwen3's full 40,960
  tokens. That made a 9 GB model need 16.4 GB, so part of it ran on the CPU. 12,288 tokens hold
  eight passages plus a long chat, and the whole model stays on the GPU.
- **The search models run at half precision on a GPU.** They share it with the LLM, and at full
  precision the three don't fit in 16 GB. Rankings are unchanged, and the vectors match an index
  built at full precision (cosine similarity above 0.9999), so no re-index is needed.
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
- [x] Answers in seconds — the model stays on the GPU
- [x] UI reachable from this computer only
- [x] Models remembered between visits
- [x] Search by file name
- [x] Click a source to open the file
- [x] Save chats between visits
- [x] Index in the background, with progress
- [x] PowerPoint, Excel and notebooks
- [x] Questions that compare two things

## Known limitations

- **File names are only used to find files.** "Where is budget_2024.pdf?" works, but "summarise
  budget_2024.pdf" searches the text inside files. Only supported file types are known at all.
- **An answer is saved once it's finished.** Refreshing or switching chats while it's still being
  written loses that question and answer.
- **During the first index, answers only cover what's been read so far.** A notice says so until
  it's done.
- **Summaries cover the 8 best passages**, not a whole long document.
- **Comparisons cover up to six things.** Beyond that, or for totals over a whole spreadsheet, answers
  only use the passages found.
- **Not read:** password-protected Office files, the old `.doc`, `.xls` and `.ppt` formats, charts,
  and text inside pictures on slides.
- **"List my PDFs" gives totals**, not the files themselves.
- **Some folder names are always skipped**: `data`, `env`, `tmp`, `Temp` and others under
  `watch.exclude_dirs` and `watch.exclude` in `config.yaml`. Remove one if you keep real files there.

## The name

From Vannevar Bush's 1945 essay *["As We May Think"](https://www.theatlantic.com/magazine/archive/1945/07/as-we-may-think/303881/)*,
which imagined the **memex**: a desk that stored everything you'd ever read and let you
retrieve it by association rather than by index. It took eighty years and a language model,
but this is roughly that.
