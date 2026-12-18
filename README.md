<div align="center">

<img src="images/brain.png" width="96" alt="Memex logo">

# Memex

**Ask questions about your own files in plain English, and get answers that cite their sources. Everything runs on your own computer.**

<sub>
Python 3.12 · LangGraph · ChromaDB · Ollama · Streamlit · 618 tests passing
</sub>

</div>

<p align="center">
  <img src="images/screenshot-chat.png" width="880" alt="Memex answering a question with inline citations and ranked sources">
</p>

---

## Contents

1. [Overview](#overview)
2. [Getting started](#getting-started)
3. [Using Memex](#using-memex)
4. [Architecture](#architecture)
5. [Privacy and security](#privacy-and-security)
6. [Performance](#performance)
7. [Measuring answer quality](#measuring-answer-quality)
8. [Tests](#tests)
9. [Design decisions](#design-decisions)
10. [Known limitations](#known-limitations)
11. [Completed milestones](#completed-milestones)
12. [About the name](#about-the-name)

## Overview

Notes, papers, documents and code tend to end up spread across thousands of files. Finding
something in them usually means remembering where it was saved. Searching by file name only
works if you remember the name, and searching the text only works if you remember the exact
words that were used.

Memex removes that step. It reads the files in the folders you choose and builds a searchable
index of their contents. You can then ask a question such as *"What loss does CycleGAN use to
keep translations faithful?"*, and Memex answers from your own files and shows which passages
the answer came from.

This approach is known as **retrieval-augmented generation (RAG)**. Instead of answering from
what a language model learned during training, the system first retrieves the passages from your
files that are most relevant to the question. It then asks a language model to write an answer
using only those passages.

### Main features

- **Answers with citations.** Every answer marks the passages it relies on with numbers such as
  `[2]`. Each passage comes from a source file that you can open with one click.
- **Fully local.** The search models, the database and the language model all run on your
  computer. No document, question or answer is sent anywhere unless you switch on the optional
  cloud model yourself.
- **Many file types.** Memex reads PDFs, Word documents, PowerPoint presentations, Excel
  workbooks, Jupyter notebooks, 22 plain-text and code formats, and images. It reads the text in
  images and scanned PDFs with optical character recognition (OCR).
- **Always up to date.** Memex watches your folders and indexes new or changed files
  automatically. The first index runs in the background, so you can ask questions while it is
  still reading.
- **Finds files by name.** A question such as *"Where is my passport_scan file?"* is answered
  from the file names, in under a second.
- **Handles comparisons.** A question about several things at once, such as *"What was the rent in
  2023 and in 2024?"*, is split into separate searches so that each part is found.
- **Keeps your chats.** Conversations are saved, so they survive a refresh or a restart.
- **Measured, not assumed.** A built-in evaluation measures answer quality against a fixed set of
  test questions, and an analytics page shows speed and quality over time.

On the computer it was developed on (an RTX 5070 Ti graphics card with 16 GB of memory), Memex
indexed **3,050 files into 42,743 passages in about 15 minutes**, not counting images, which take
about 0.2 seconds each to read. A typical answer is complete in **4 to 7 seconds**. See
[Performance](#performance) for details.

## Getting started

### Requirements

- **Python 3.10 or newer.**
- **[Ollama](https://ollama.com)**, which runs the language model locally.
- **About 14 GB of disk space** for the models. The answer model, `qwen3:14b`, takes 9.3 GB, and the
  embedding and re-ranking models take about 2 GB each.
- **A graphics card that supports CUDA** is strongly recommended. Without one, set
  `embedding.device` to `cpu` in `config.yaml`, and consider a smaller answer model such as
  `qwen2.5:7b` for `llm.model`.

### Installation

```bash
# 1. Install the Python packages
pip install -r requirements.txt

# 2. Download the answer model
ollama pull qwen3:14b

# 3. Choose the folders to index (optional)
#    watch.directories in config.yaml is set to "~", your home folder.
#    Replace it with narrower folders, for example "~/Documents", if you prefer.
#    The embedding and re-ranking models download automatically on the first run.

# 4. Start Memex
python main.py            # checks that everything is ready, then opens the app
streamlit run ui/app.py   # starts the app directly, without the checks
```

### First run

Open <http://localhost:8501> in your browser. Memex asks you to choose a language model and an
embedding model, then shows a **Launch Index** button. When you click it, the chat opens and
Memex starts reading your files in the background. The sidebar shows its progress, and a notice
explains that answers only cover the files read so far.

The first index takes a while. Later starts only read files that are new or have changed. Memex
remembers your models, so later visits open straight into the chat. To switch models, use
**Change models** in the sidebar.

### Configuration

All settings live in `config.yaml`: the watched folders, the folders and file patterns to skip,
the passage size, the models, the number of passages retrieved and kept, and the interface
options. A `.env` file can override the settings that should stay out of version control:

| Variable | Purpose |
|---|---|
| `LLM_PROVIDER` | Which model writes the answers: `ollama` (the default) or `claude` |
| `OLLAMA_MODEL`, `EMBED_MODEL`, `RERANKER_MODEL` | The models to use. The setup page saves the first two here. |
| `OLLAMA_HOST` | The address of Ollama. The default is `http://localhost:11434`. |
| `ANTHROPIC_API_KEY`, `CLAUDE_MODEL` | Used only when `LLM_PROVIDER` is `claude` |
| `LOG_LEVEL` | How much detail the log file records |

Two settings in the `llm` section of `config.yaml` have the largest effect on speed:

| Setting | Default | Effect |
|---|---|---|
| `num_ctx` | `12288` | The number of tokens the model can hold at once. If it is set too high, the model no longer fits in the graphics card's memory and becomes several times slower. |
| `think` | `true` | Whether the model reasons silently before answering. Setting it to `false` makes answers faster but less accurate. |

## Using Memex

### Asking questions

Type a question in the chat box. Memex searches your files, writes an answer from the passages
it found, and lists those passages beneath the answer. Numbers in the answer, such as `[2]`,
refer to the passages in that list. Follow-up questions can refer back to the conversation, for
example *"And what about the second one?"*. Memex rewrites them into complete questions before
searching.

The **Search filters** in the sidebar narrow the search to certain file types, folders or
modification dates.

### Finding a file

To find a file rather than its contents, ask for it by name, for example *"Where is my
passport_scan file?"* or *"Find the FrameSmith readme file"*. Memex answers from the file names
alone, without the language model, so the answer appears in under a second. Capital letters,
accents, spaces, underscores and hyphens do not matter, and a folder name can narrow the search.
This also finds files that contain no text, such as a photo. If no file name matches, Memex
searches the contents of your files instead.

### Opening a source

Every source under an answer is a button. Clicking it opens documents, images and web pages in
the program your computer normally uses for them. Code and configuration files are shown in
their folder instead, because on Windows, "opening" a `.py` or `.js` file runs it. The list of
file types that open directly is `OPENABLE` in `utils/open_file.py`.

### Saved chats

Every finished answer is saved together with its sources. A refresh or restart brings back your
most recent chat, and the sidebar lists the earlier ones. **New chat** starts a conversation
without the earlier questions as context. **Delete this chat** asks for confirmation and then
removes the chat permanently.

### Analytics

<p align="center">
  <img src="images/screenshot-analytics.png" width="880" alt="Analytics page: index growth, chunks by file type, query latency and retrieval quality">
</p>

<p align="center"><sub>A one-day-old index of this repository, so the growth chart still shows a single point. The first answer's time includes loading the model.</sub></p>

The **Analytics** view in the sidebar shows how the system performs:

- **Index growth** shows how many passages have been indexed over time, and which file types
  they come from.
- **Query latency** shows, for each question, how long the first word and the finished answer
  took.
- **Retrieval quality** shows the result of every saved evaluation run next to the re-ranker's
  confidence in its best passage for each question asked in the app. The evaluation is the real
  measure. The confidence is only an indication, because questions asked in the app have no
  known correct answer, and the page says so. Results from different sets of test questions are
  never combined into one trend line.

The log behind these charts stores timings and scores only. It never stores the question or the
answer.

## Architecture

### System overview

Memex has two flows that meet in a shared store. **Indexing** reads your files and saves what it
learns about them. **Answering** searches what was saved and writes an answer.

```mermaid
flowchart TB
    subgraph ING["Indexing a file · ingestion/"]
        FILES(["📁 <b>Your files</b><br/>PDF · Word · PowerPoint · Excel<br/>notebooks · code · images"])
        WATCH["<b>Watcher + background run</b><br/>watcher.py · background.py"]
        PARSE["<b>Read and cut into passages</b><br/>parser.py · ocr.py · chunker.py"]
        EMBED["<b>Embed</b> · bge-m3<br/>embedder.py"]
        FILES --> WATCH --> PARSE --> EMBED
    end

    subgraph ASK["Answering a question · ui/ + agents/"]
        YOU(["🙋 <b>You</b>"])
        CHAT["<b>Chat page</b><br/>app.py · components.py"]
        ROUTE["<b>Router</b> · router.py<br/>small talk, index stats: instant reply"]
        FIND["<b>File finder</b> · file_finder.py<br/>a matching name: list of files"]
        SEARCH["<b>Hybrid search</b><br/>meaning + keywords, top 50<br/>search.py · query_agent.py"]
        RERANK["<b>Re-rank</b> · bge-reranker-v2-m3<br/>reranker.py"]
        ANSWER["<b>Write the answer</b> · qwen3:14b<br/>streams into the chat, with citations<br/>summarizer.py"]
        YOU --> CHAT --> ROUTE
        ROUTE -->|"a real question"| FIND
        FIND -->|"no name matches"| SEARCH
        SEARCH --> RERANK
        RERANK -->|"best 8–12 passages"| ANSWER
    end

    subgraph STORE["Storage · data/ · on this computer"]
        VEC[("<b>ChromaDB</b><br/>a vector per passage")]
        MAN[("<b>manifest.db</b><br/>files · passages · keywords")]
        CHATS[("<b>chats.db</b><br/>saved chats")]
    end

    EMBED -->|"vectors"| VEC
    PARSE -->|"text and fingerprint"| MAN
    SEARCH -.->|"reads"| VEC
    SEARCH -.->|"reads"| MAN
    FIND -.->|"reads file names"| MAN
    ANSWER -.->|"the chat is saved"| CHATS
    ANSWER ~~~ VEC
    ANSWER ~~~ MAN

    classDef input fill:#DBEAFE,stroke:#1D4ED8,color:#0B1F44,stroke-width:1.5px
    classDef process fill:#DCFCE7,stroke:#15803D,color:#052E16,stroke-width:1.5px
    classDef storage fill:#FFEDD5,stroke:#C2410C,color:#431407,stroke-width:1.5px
    classDef model fill:#F3E8FF,stroke:#7E22CE,color:#3B0764,stroke-width:1.5px
    classDef ui fill:#FEE2E2,stroke:#B91C1C,color:#450A0A,stroke-width:1.5px
    classDef decision fill:#FEF9C3,stroke:#A16207,color:#422006,stroke-width:1.5px
    class FILES,YOU input
    class WATCH,PARSE,SEARCH process
    class EMBED,RERANK,ANSWER model
    class VEC,MAN,CHATS storage
    class CHAT ui
    class ROUTE,FIND decision
    style ING fill:#22C55E14,stroke:#22C55E,stroke-dasharray:4 3
    style ASK fill:#3B82F614,stroke:#3B82F6,stroke-dasharray:4 3
    style STORE fill:#F9731614,stroke:#F97316,stroke-dasharray:4 3
```

<sub>🟦 you and your files · 🟥 interface · 🟨 decides where a question goes · 🟩 processing · 🟪 uses an AI model · 🟧 stored on this computer</sub>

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
| | `file_finder.py` | Answers requests for a file by its name |
| | `query_agent.py` | Retrieves candidate passages by meaning and by keywords |
| | `reranker.py` | Re-scores the candidates and keeps the best ones |
| | `search.py` | Combines retrieval and re-ranking, and searches each part of a multi-part question |
| | `summarizer.py`, `ollama_llm.py` | Write the answer with the language model, and split or rewrite questions |
| | `graph.py` | Connects the steps above into one pipeline |
| `ui/` | `app.py`, `components.py` | The Streamlit interface: the chat, the sidebar and the sources |
| | `analytics.py`, `model_setup.py` | The analytics view and the model setup page |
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

```mermaid
flowchart TD
    START(["<b>A new or changed file</b><br/>from a background run or the watcher"])
    TYPE{"Supported<br/>type?"}
    HASH["<b>Fingerprint the contents</b><br/>SHA-256"]
    SAME{"Changed since<br/>last time?"}
    PARSE["<b>Read the text</b><br/>PDF · Office · notebooks · OCR"]
    TEXT{"Any text?"}
    CHUNK["<b>Cut into passages</b><br/>~800 characters each"]
    EMBED["<b>Embed each passage</b><br/>bge-m3 on the GPU"]
    IGNORE(["Ignored"])
    SKIP(["Skipped: nothing to do"])
    EMPTY[("<b>Recorded as 'no text'</b><br/>so it isn't read again")]

    subgraph SAVE["Saved in this order: closing Memex at any moment loses nothing"]
        direction TB
        S1[("<b>1 · New vectors</b><br/>ChromaDB")]
        S2[("<b>2 · Passages + fingerprint</b><br/>manifest.db, all at once")]
        S3["<b>3 · Delete the old vectors</b>"]
        S1 --> S2 --> S3
    end

    START --> TYPE
    TYPE -->|no| IGNORE
    TYPE -->|yes| HASH --> SAME
    SAME -->|no| SKIP
    SAME -->|yes| PARSE --> TEXT
    TEXT -->|no| EMPTY
    TEXT -->|yes| CHUNK --> EMBED --> S1

    classDef input fill:#DBEAFE,stroke:#1D4ED8,color:#0B1F44,stroke-width:1.5px
    classDef process fill:#DCFCE7,stroke:#15803D,color:#052E16,stroke-width:1.5px
    classDef storage fill:#FFEDD5,stroke:#C2410C,color:#431407,stroke-width:1.5px
    classDef model fill:#F3E8FF,stroke:#7E22CE,color:#3B0764,stroke-width:1.5px
    classDef decision fill:#FEF9C3,stroke:#A16207,color:#422006,stroke-width:1.5px
    classDef stop fill:#F1F5F9,stroke:#64748B,color:#1E293B,stroke-width:1.5px
    class START input
    class HASH,PARSE,CHUNK,S3 process
    class EMBED model
    class S1,S2,EMPTY storage
    class TYPE,SAME,TEXT decision
    class IGNORE,SKIP stop
    style SAVE fill:#F9731614,stroke:#F97316,stroke-dasharray:4 3
```

### Answering a question

Answering a question involves deciding what kind of message it is, finding the most relevant
passages, and writing an answer from them.

**1. Routing.** Some messages need no search at all. A greeting, a thank-you or a question about
the index itself ("How many files do you have?") receives an immediate reply. The router gives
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

```mermaid
sequenceDiagram
    autonumber
    actor You
    box Interface
        participant UI as Streamlit UI
    end
    box Answering
        participant R as Router +<br/>file finder
        participant S as Hybrid search
        participant X as Re-ranker
    end
    box AI model
        participant L as qwen3:14b<br/>(Ollama)
    end
    box Storage
        participant D as chats.db +<br/>query log
    end

    You->>UI: "And how does it compare with Paxos?"

    rect rgba(234,179,8,0.12)
        Note over UI,R: Route
        UI->>R: What kind of message is this?
        R-->>UI: A real question, and no file name matches
    end

    rect rgba(168,85,247,0.10)
        Note over UI,L: Prepare (only when needed, without thinking: ~0.4 s each)
        opt Refers back to the chat ("it", "that")
            UI->>L: Reword it to stand on its own
            L-->>UI: "How does Raft compare with Paxos?"
        end
        opt Asks about several things ("and", "vs", "compare")
            UI->>L: Split it into single questions
            L-->>UI: "How does Raft work?" · "How does Paxos work?"
        end
    end

    rect rgba(34,197,94,0.10)
        Note over UI,X: Search
        loop Each part, and the whole question
            UI->>S: Search by meaning + by keywords
            S->>X: Top 50 passages, merged (RRF)
            X-->>UI: The best 8
        end
        Note over UI: Parts take turns: up to 12 passages
    end

    rect rgba(59,130,246,0.10)
        Note over UI,L: Answer
        UI->>L: Passages + the last 6 messages
        Note over L: Thinks silently first
        L-->>You: Answer streams in, citing [1], [2] …
    end

    rect rgba(249,115,22,0.10)
        Note over UI,D: Save
        UI->>D: The chat, and timings (never the text)
    end
```

### Opening the app

When Memex starts, it decides whether to show the setup page, wait for you to start indexing, or
open the chat straight away.

```mermaid
flowchart TD
    O(["<b>Open or refresh Memex</b>"])
    A{"Models chosen before,<br/>and ready to use?"}
    B{"Index launched<br/>before?"}
    SET["<b>Setup</b><br/>starts on the models in use"]
    RDY["<b>Ready to index</b><br/>waits for your click"]
    UPD["<b>Chat opens at once</b><br/>with your latest chat<br/>index catches up in the background"]
    CHAT(["<b>Up to date</b><br/>the watcher keeps it current"])

    O --> A
    A -->|no| SET
    A -->|yes| B
    B -->|no| RDY
    B -->|yes| UPD
    SET -->|"Launch Index"| UPD
    RDY -->|"Launch Index"| UPD
    UPD --> CHAT
    CHAT -.->|"Change models"| SET

    classDef input fill:#DBEAFE,stroke:#1D4ED8,color:#0B1F44,stroke-width:1.5px
    classDef process fill:#DCFCE7,stroke:#15803D,color:#052E16,stroke-width:1.5px
    classDef ui fill:#FEE2E2,stroke:#B91C1C,color:#450A0A,stroke-width:1.5px
    classDef decision fill:#FEF9C3,stroke:#A16207,color:#422006,stroke-width:1.5px
    class O input
    class A,B decision
    class SET,RDY ui
    class UPD,CHAT process
```

### Data storage

All data is stored in the `data/` folder on your computer. The manifest database (`manifest.db`)
and ChromaDB together form the index. Both can be deleted, and Memex rebuilds them from your
files. Chats cannot be rebuilt, so they are kept in a separate database, `chats.db`. Each passage
in the manifest is linked to its vector in ChromaDB by a shared identifier, `chroma_id`.

```mermaid
erDiagram
    FILES ||--o{ CHUNKS : "is cut into"
    CHUNKS ||--|| CHUNKS_FTS : "keyword index"
    CHUNKS ||--|| CHROMA_VECTORS : "same chroma_id"
    CHATS ||--o{ TURNS : "holds"

    FILES {
        int id PK
        text file_path UK "absolute path"
        text file_hash "SHA-256, empty means read again"
        text extension
        int chunk_count "0 means no text"
        text indexed_at
    }
    CHUNKS {
        int id PK
        int file_id FK
        int chunk_index "position in the file"
        text chroma_id UK
        int char_count
    }
    CHUNKS_FTS {
        text chroma_id
        text text "FTS5, BM25 ranking"
    }
    CHROMA_VECTORS {
        text id PK "the chroma_id"
        vector embedding "1024 numbers"
        text document "the passage"
        json metadata "path, name, type"
    }
    INDEX_RUNS {
        int id PK
        text trigger "startup or manual"
        text status "completed, interrupted, ..."
        int files_indexed
    }
    QUERY_LOG {
        int id PK
        text intent
        real latency_s
        real top_score "never the question"
    }
    CHATS {
        int id PK
        text title "the first question"
    }
    TURNS {
        int id PK
        int chat_id FK
        text question
        json answer "with its sources"
        text asked_at
    }
```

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
re-indexing. While the cloud model is active, the footer of the sidebar changes from *"100%
local"* to *"answers sent to cloud"*, so the privacy claim is never silently wrong.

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
pytest tests/ -q
```

The 618 tests take about two minutes. They never touch your real index: the vector store, the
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

## Known limitations

- **File names are used only to find files.** *"Where is budget_2024.pdf?"* works, but *"Summarise
  budget_2024.pdf"* searches the text of all files rather than that one file. Only supported file
  types are recorded at all.
- **An answer is saved only once it is complete.** Refreshing the page or switching chats while an
  answer is being written loses that question and answer.
- **During the first index, answers only cover the files read so far.** A notice in the chat says
  so until indexing is complete.
- **Summaries cover the most relevant passages,** not the whole of a long document.
- **Comparisons cover up to six items.** Beyond that, and for totals over a whole spreadsheet,
  answers can only use the passages that were found.
- **Some files are not read:** password-protected Office files, the older `.doc`, `.xls` and
  `.ppt` formats, charts, and text inside pictures on slides.
- **"List my PDFs" returns totals,** not the files themselves.
- **Some folder names are always skipped,** including `data`, `env`, `tmp` and `Temp`. The full
  lists are `watch.exclude_dirs` and `watch.exclude` in `config.yaml`. Remove a name from them if
  you keep real files in such a folder.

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

## About the name

The name comes from Vannevar Bush's 1945 essay *["As We May Think"](https://www.theatlantic.com/magazine/archive/1945/07/as-we-may-think/303881/)*,
which imagined the **memex**: a desk that would store everything its owner had read and let them
retrieve it by association rather than by index. It took eighty years and a language model, but
this project is a modest attempt at that idea.
