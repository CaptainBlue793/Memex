# How Memex Works

The technical side of Memex: how it is built, how fast it is, how its answers are measured, and why
it is built this way. For installing and using it, see the [guide](guide.md).

## Architecture

### System overview

Memex has two flows that meet in a shared store. **Indexing** reads your files and saves what it
learns about them. **Answering** searches what was saved and writes an answer.

<p align="center">
  <img src="../images/diagrams/01-system-overview.svg" alt="System overview: files are watched, read, cut into passages and embedded with bge-m3 into ChromaDB and the SQLite manifest; questions go from the Streamlit chat page through the router, file finder and search with re-ranking to qwen3:14b in Ollama">
</p>

<sub>🟦 you and your files · 🟥 interface · 🟨 decides where a question goes · 🟩 processing · 🟪 uses an AI model · 🟧 stored on this computer</sub>
<br><sub>Icons mark the technology in each step: Streamlit for the interface, Hugging Face for the <code>bge</code> models, ChromaDB and SQLite for storage, and Ollama for <code>qwen3:14b</code>. The diagrams are drawn from the sources in <a href="diagrams/"><code>docs/diagrams/</code></a>.</sub>

### Components

| Folder | Module | Responsibility |
|---|---|---|
| `ingestion/` | `watcher.py` | Walks the watched folders, reacts to file changes, and runs each file through the indexing steps |
| | `background.py` | Runs indexing in a background thread, reports progress, and pauses while an answer is written |
| | `parser.py`, `ocr.py` | Extract the text from each file type, using OCR for images and scanned PDFs |
| | `chunker.py` | Splits text into passages of about 800 characters |
| | `embedder.py` | Converts each passage into a vector with the embedding model |
| `storage/` | `manifest.py`, `schema.sql` | The SQLite database of files, passages, the keyword index, indexing runs and timings |
| | `vector_store.py` | Stores and searches the passage vectors in ChromaDB |
| | `chat_store.py` | Saves and loads chats |
| `agents/` | `router.py` | Recognises small talk and questions about the index, which need no search |
| | `overview.py`, `projects.py` | Answer questions about all your files: projects, recent work |
| | `file_finder.py` | Answers requests for a file by its name |
| | `query_agent.py` | Retrieves candidate passages by meaning and by keywords |
| | `reranker.py` | Re-scores the candidates and keeps the best ones |
| | `search.py` | Combines retrieval and re-ranking, and searches each part of a multi-part question |
| | `summarizer.py`, `ollama_llm.py` | Write the answer with the language model, and split or rewrite questions |
| | `graph.py` | Connects the steps above into one pipeline |
| `ui/` | `app.py`, `components.py` | The Streamlit interface: the chat, the left panel's tabs and the sources |
| | `analytics.py`, `model_setup.py` | The Analytics tab and the model setup page |
| `eval/` | `run_eval.py`, `harness.py` | Measure answer quality against the test questions in `golden.yaml` |
| *(project root)* | `main.py` | Checks that Ollama and the models are ready, then starts the app |

### Indexing a file

Indexing turns each file into passages that can be searched both by meaning and by keyword.

**Watching.** A watcher walks the folders listed in `config.yaml` and reacts to changes as they
happen. It skips 41 folder names that never contain useful documents, such as `AppData`,
`node_modules` and `.git`, and never enters folders that hold credentials. It also skips
Windows junctions, which could otherwise send the scan in circles, and files that OneDrive keeps
only in the cloud, because reading them would force a download.

**Running in the background.** Indexing runs in a separate thread, so the app can be used while
it works. Text files come first, because reading images is much slower, and newer files come
before older ones. Indexing pauses while an answer is being written, so that it does not slow the
answer down. If Memex is closed partway through, the next start continues where it stopped and
repeats any file that was only partly saved.

**Reading.** Memex extracts text from PDFs (with `pdfminer.six`), Word documents
(`python-docx`), PowerPoint presentations (`python-pptx`), Excel workbooks (`openpyxl`), Jupyter
notebooks, and 22 plain-text and code formats. Some formats need extra care so that their
passages still make sense on their own:

- **Excel:** every row repeats its column names and, if the workbook has several sheets, the name
  of its sheet. On its own, "900" means nothing; "2023: Category: Rent | Monthly cost: 900" does.
  Memex reads up to 5,000 rows per sheet and about one million characters per workbook.
- **PowerPoint:** slides are numbered and include their tables, SmartArt diagrams and speaker
  notes.
- **Notebooks:** Memex reads the notes, the code and the text results, and leaves out the
  surrounding JSON and any images.

**Optical character recognition** reads text that exists only as an image: screenshots, photos of
whiteboards and scanned PDFs. It uses RapidOCR, which runs PaddleOCR's models on ONNX Runtime and
installs as an ordinary Python package. PDFs are checked page by page, so in a typed report with
a few scanned pages, only the scanned pages go through OCR. Images smaller than 256 pixels are
skipped as icons, large images are reduced in size first, and an image that yields fewer than 12
characters counts as containing no text. A file without text is still recorded, so it is not read
again on the next start. Across 17,000 images, OCR took about 0.2 seconds per image.

**Splitting and embedding.** The text is split into passages of about 800 characters, broken at
natural boundaries such as paragraphs, with 100 characters of overlap between neighbouring
passages. The embedding model, `BAAI/bge-m3`, then converts each passage into a **vector**: a list
of 1,024 numbers that represents its meaning. Passages with similar meanings have similar vectors,
which is what makes it possible to search by meaning. The vectors are stored in ChromaDB.

**Detecting changes.** The manifest database stores a fingerprint (a SHA-256 hash) of each
file's contents. A file whose fingerprint has not changed is skipped, so unchanged files are never
processed again.

<p align="center">
  <img src="../images/diagrams/02-indexing.svg" alt="Indexing a file: check the type and SHA-256 fingerprint, read the text, cut it into passages, embed them, then save new vectors to ChromaDB, passages and fingerprint to manifest.db, and delete the old vectors">
</p>

### Answering a question

Answering a question involves deciding what kind of message it is, finding the most relevant
passages, and writing an answer from them.

**1. Routing.** Some messages need no search at all. A greeting, a thank-you or a question about
the index itself ("How many files do you have?", "How many projects do I have?", "What have I
been working on lately?") receives an immediate reply, built from the index. The router gives
such a reply only when the *whole* message is small talk or about the index. A message with
anything else in it goes to the search, so "great, thanks" is treated as thanks, while "great
expectations summary" is searched for. An unnecessary search costs a few seconds, whereas a wrong
canned reply loses the question entirely.

**2. Finding a file by name.** If the question asks for a file and a file name matches, the list
of matching files is the answer. Otherwise, the question continues to the search.

**3. Preparing the question.** A follow-up that refers back to the conversation, such as *"What
about its licence?"*, is first rewritten into a complete question. A question that asks about
several things, such as *"What was the rent in 2023 and in 2024?"*, is split into separate
questions. Without this step, the best passages can all be about one of the things, and the
answer then wrongly reports the other as missing. The language model performs both steps
without its slower reasoning mode, in about 0.4 seconds each, and only when the wording suggests
they are needed.

**4. Searching.** The search runs in two stages:

| Stage | What it does | Why it is needed |
|---|---|---|
| **Hybrid retrieval** | Finds the 50 most promising passages by combining two searches: one by meaning, which compares vectors, and one by keywords, which uses BM25 ranking in SQLite's FTS5 index. The two result lists are merged with Reciprocal Rank Fusion. | Searching by meaning can miss exact identifiers, such as error codes and function names. Keyword search finds them. |
| **Re-ranking** | A second model, the cross-encoder `BAAI/bge-reranker-v2-m3`, scores each of the 50 passages against the question and keeps the best 8. | The embedding model compares the question and each passage separately, which is fast but approximate. The cross-encoder reads them together, which is much more accurate and still affordable for 50 passages. |

For a question that was split up, each part is searched separately, and so is the whole question.
The parts, the whole question and its keyword matches then take turns contributing passages, up
to 12 in total, so that no part is crowded out. In a test of 12 such questions over spreadsheets
and notes, each asked three times, all 36 answers were correct.

**5. Writing the answer.** The language model, `qwen3:14b` running in Ollama, receives the
passages and the last six messages of the conversation. It is instructed to answer only from the
passages and to cite them by number. Because it sees only the passages that the search returned,
it is also told to say that it did not find something, rather than claim that your files do not
contain it. The answer appears word by word as it is written.

<p align="center">
  <img src="../images/diagrams/03-answering.svg" alt="Answering a question: the chat page routes the message, has qwen3:14b rewrite or split it if needed, searches each part with re-ranking, then streams an answer with citations">
</p>

### Opening the app

When Memex starts, it decides whether to show the setup page, wait for you to start indexing, or
open the chat straight away.

<p align="center">
  <img src="../images/diagrams/04-startup.svg" alt="Opening the app: setup if the models are not ready, wait for Launch Index if nothing was indexed, otherwise open the chat while the index catches up">
</p>

### Data storage

All data is stored in the `data/` folder on your computer. The manifest database (`manifest.db`)
and ChromaDB together form the index. Both can be deleted, and Memex rebuilds them from your
files. Chats cannot be rebuilt, so they are kept in a separate database, `chats.db`. Each passage
in the manifest is linked to its vector in ChromaDB by a shared identifier, `chroma_id`.

<p align="center">
  <img src="../images/diagrams/05-data-storage.svg" alt="Data storage: the files, chunks, keyword index, index runs and query log tables in manifest.db, the passage vectors in ChromaDB linked by chroma_id, and chats with their turns in chats.db">
</p>

## Privacy and security

**Everything runs locally.** Embedding, retrieval, re-ranking and answer generation all run on
your computer. There are no API keys, no costs per question, and no third party that can read
your documents.

**Only this computer can open the app.** The interface has no login, so it accepts connections
only from the computer it runs on. This is set by `server.address` in `.streamlit/config.toml`.
`main.py` and `memex.bat` apply the setting automatically. If you run `streamlit run` yourself,
run it from the project folder so that the setting is used. Ollama has its own network settings,
which are worth checking separately.

**Secrets are never indexed.** Files such as `.env`, `*.pem`, `*.key` and `id_rsa*`, and folders
such as `.ssh` and `.aws`, are excluded both by file pattern and by folder name. Anything stored
in the index can later appear in an answer, so credentials must never enter it.

**What is stored.** Chats are saved in `data/chats.db`, which, like the index itself, is not
encrypted. Deleting a chat overwrites its text rather than only hiding it. Questions are never
written to the log file, and the analytics log records timings and scores, never the text of a
question or an answer.

**The optional cloud model.** Setting `LLM_PROVIDER=claude` sends the final step, writing the
answer, to the Anthropic API for higher answer quality. This means that the question and the
retrieved passages leave your computer. Retrieval stays local, and switching does not require
re-indexing. While the cloud model is active, the footer of the left panel changes from *"100%
Local"* to *"Answers Sent To Cloud"*, so the privacy claim is never silently wrong.

## Performance

The figures below were measured in December 2026 on an RTX 5070 Ti with 16 GB of memory, using
`qwen3:14b`. Eight questions were asked in the app, with this repository indexed (82 files,
733 passages). A larger index increases the search time, but not the time the model spends
reasoning and writing.

| Step | Median | Range |
|---|---|---|
| Search and re-ranking | 0.3 s | 0.2–0.6 s |
| First word of the answer | 4.1 s | 3.2–4.7 s |
| **Finished answer** | **6.0 s** | 4.2–6.8 s |

Most of the time before the first word is the model reasoning. The first question after a pause
takes a few seconds longer, because Ollama has to load the model again.

On the same computer, Memex indexed 3,050 files into 42,743 passages in about 15 minutes, not
counting images, which take about 0.2 seconds each to read.

All the models share one graphics card, and **answers stay fast only while everything fits in
its memory**. When any part spills over into the computer's main memory, it slows down sharply:

| | Does not fit | Fits (current settings) | How |
|---|---|---|---|
| Language model memory | 16.4 GB | 11.2 GB | `llm.num_ctx: 12288` |
| Language model writing speed | 10 tokens/s | 78 tokens/s | same |
| Search models' peak memory | 6.1 GB | 3.1 GB | half precision |
| Re-ranking 50 passages while the language model is loaded | over 60 s | 0.2–0.3 s | same |
| Finished answer (four sample questions) | 38–76 s | 5–9 s | `llm.num_ctx: 12288` |

On a graphics card with less memory, choose a smaller `llm.model` or a lower `num_ctx`.

## Measuring answer quality

The quality of a retrieval system is easy to overestimate by trying a few questions by hand. The
`eval/` folder therefore measures it against a fixed set of test questions, so that every change
is judged by numbers:

```bash
python eval/run_eval.py              # measures retrieval and the generated answers
python eval/run_eval.py --no-answers # measures retrieval only; no language model needed
```

The evaluation indexes its own small collection of documents into a temporary store, so it never
touches your real index. It saves its results in `eval/results/` as JSON. Run it again after
changing the embedding model, the number of passages retrieved (`top_k`), the fusion setting
(`rrf_k`) or the passage size, to see whether quality has changed.

### Metrics

| Metric | Meaning |
|---|---|
| **Hit@1** | How often the correct source is the first passage found |
| **Hit@3** | How often the correct source is among the first three |
| **MRR** (mean reciprocal rank) | The average of 1 divided by the position of the first correct source. A score of 1.0 means it is always first. |
| **Recall@5** | The share of all expected sources that appear among the first five passages |
| **Keyword coverage** | The share of expected key terms that appear in the generated answer |
| **Source citation** | How often the answer cites the expected source |

### The test collection

A test collection of unrelated documents would be of little use: every question could be
answered by topic alone, and every metric would reach 1.0 regardless of any change. The 23 test
documents are therefore deliberately similar to one another. They include four consensus
protocols, five documents about attention, four vector databases, four Python topics, three
image-translation models, and two configuration files that differ only in their numbers. Answering
correctly requires finding the right document within a group of similar ones.

Each of the 45 test questions is labelled with the ability it tests, so that a drop in quality
can be traced to its cause:

| Category | What it tests |
|---|---|
| `near-duplicate` | Choosing the right document among several on the same topic |
| `contrastive` | Telling documents apart by one detail, such as paired versus unpaired training |
| `ambiguous` | Questions that several documents answer correctly; Recall@5 is the relevant metric |
| `lexical` | Exact identifiers such as `MEMEX-E402`, `lru_cache` and `PatchGAN`, which rely on keyword search |
| `paraphrase` | Questions that share almost no words with their source, which rely on search by meaning |
| `multi-hop` | Questions that need two documents; Recall@5 shows whether both were found |
| `comparison` | The same question about two subjects, each covered in its own document |
| `distractor` | A document that uses the same keyword in another sense, such as attention in psychology |

### Results

With the full pipeline, the evaluation scores **Hit@1 97.8%, Hit@3 100%, MRR 0.989 and
Recall@5 100%**. The generated answers reach **100% keyword coverage** and cite the expected
source **100% of the time**. These two answer metrics show that the language model stays faithful
to what retrieval gave it. With `llm.think` set to `false`, keyword coverage drops to 95.2%, and
one answer is plainly wrong.

The retrieval metrics are the ones that change when the pipeline changes. The following
comparison was measured on the 42 questions that existed before the `comparison` category was
added:

| Configuration | Hit@1 | MRR | `paraphrase` | `lexical` |
|---|---|---|---|---|
| **Full pipeline** (hybrid retrieval and re-ranking) | **97.6%** | **0.988** | 100% | 100% |
| Search by meaning only (no keyword search) | 97.6% | 0.988 | 100% | 100% |
| No re-ranking | 95.2% | 0.972 | 75% | 100% |
| Search by meaning only, no re-ranking | 90.5% | 0.948 | 50% | 86% |

Three conclusions follow from these results:

- **The re-ranker is worth its cost.** Without it, Hit@1 on paraphrased questions, which share no
  words with their source, falls from 100% to 50%.
- **Keyword search acts as insurance at this scale.** Removing it changes nothing while the
  re-ranker is active, and only shows an effect (lexical questions fall from 100% to 86%) once
  the re-ranker is also removed. With only 23 documents, search by meaning already finds the
  right passage. Keyword search is intended for a real index of tens of thousands of passages,
  which this test collection is too small to represent. This is stated plainly so as not to imply
  a measurement that was not made.
- **Negation is the remaining weakness.** The one question the full pipeline gets wrong is *"Which
  image translation model requires matched training pairs?"*. The CycleGAN document ranks first
  because it begins with "without needing matched pairs": it contains every important word of the
  question, yet says the opposite. The re-ranker causes this error; without it, the question is
  answered correctly.

## Tests

```bash
uv run --group installer --group release pytest tests/ -q
```

The 1,063 tests take about three minutes (without the two groups, the setup wizard's tests are
skipped). They never touch your real index: the vector store, the
manifest and the evaluation all run in temporary folders, and the watcher's event handling is
tested with simulated file events. The embedding tests load the real embedding model, so the
first run needs it in the Hugging Face cache, or a network connection to download it.

## Design decisions

- **The model's context window is limited.** By default, Ollama reserves room for qwen3's full
  context of 40,960 tokens. That made a 9 GB model need 16.4 GB of memory, so part of it ran on
  the processor instead of the graphics card. A limit of 12,288 tokens holds twelve passages and
  a long conversation, and the whole model stays on the graphics card.
- **The search models run at half precision.** They share the graphics card with the language
  model, and at full precision the three do not fit in 16 GB. The rankings are unchanged, and the
  vectors match those of an index built at full precision (cosine similarity above 0.9999), so no
  re-indexing was needed.
- **Unchanged files are never processed again.** Storing a fingerprint of each file's contents
  means re-indexing skips everything that has not changed. Re-embedding 3,000 files to pick up a
  single edit would make the system unusable in practice.
- **A change of embedding model is detected.** Different embedding models produce vectors of
  different lengths. Instead of failing in a confusing way when a question is asked,
  `ensure_dimension()` detects the mismatch, empties the vector store and starts a full rebuild.
  Because that reset deletes data, a session that has not chosen its models reads them from
  `.env` or `config.yaml`, and never falls back to a built-in default whose vectors could have a
  different length.
- **Each file is saved in a safe order.** The vector store and the manifest database cannot share a
  transaction, so Memex saves the new vectors first, then the file's passages and fingerprint in
  one transaction, and deletes the old vectors last. A file is marked as done only together with
  its passages. If Memex stops at any point, the next run first repairs whatever an earlier run
  left incomplete.
- **Changes are handled once a file has settled.** Editors often save a large file in several
  bursts. The watcher waits until the bursts stop (two seconds by default) before indexing, so it
  reads the finished file rather than a partly written one.
- **Exclusions apply to deletions as well as changes.** When only changes were filtered, deleted
  excluded files still reached the database. Because SQLite's own temporary files sit next to the
  index, each database write produced another deletion event, and the watcher fed itself. Both
  kinds of event are now filtered, and removing a file that was never indexed does nothing.
- **Passages are labelled with a single number.** When each passage carried both its number in
  the answer and its position in its file, the model sometimes cited the wrong one, pointing to a
  passage that did not exist. Each passage now carries only the number to cite.

## Completed milestones

- [x] A harder test collection, with near-duplicate documents and ambiguous questions
- [x] Numbered citations within answers
- [x] OCR for scanned PDFs and images
- [x] An analytics page showing index growth, answer speed and retrieval quality over time
- [x] Search filters for file type, folder and date
- [x] Answers within seconds, with the model kept on the graphics card
- [x] An interface reachable only from this computer
- [x] Models remembered between visits
- [x] Search by file name
- [x] Sources that open with a click
- [x] Chats saved between visits
- [x] Indexing in the background, with progress shown
- [x] PowerPoint, Excel and Jupyter notebooks
- [x] Questions that compare two or more things
- [x] A split screen: the chat beside tabs for chats, analytics and settings
- [x] Starter questions about all your files: projects, recent work and counts
