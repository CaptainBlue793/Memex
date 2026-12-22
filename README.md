<div align="center">

<img src="images/brain.png" width="96" alt="Memex logo">

# Memex

**Ask questions about your own files in plain English, and get answers that cite their sources. Everything runs on your own computer.**

<sub>
Python 3.12 · LangGraph · ChromaDB · Ollama · Streamlit · 1,053 tests passing
</sub>

<p>
  <a href="https://github.com/CaptainBlue793/Memex/releases/latest/download/MemexSetup.exe"><b>⬇ Download Memex for Windows</b></a>
  &nbsp;·&nbsp; NVIDIA GPU with 8 GB+ &nbsp;·&nbsp; <a href="#install-on-windows">install guide</a>
</p>

</div>

<p align="center">
  <img src="images/screenshot-chat.png" width="880" alt="Memex with its Settings tab open in the left half, answering a question in the right half with an inline citation and its sources">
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
- **Answers questions about all your files.** *"How many projects do I have?"*, *"What have I
  been working on lately?"* and *"How many PDFs do I have?"* are answered from the whole index in
  under a second, without the language model. These and three more sit on an empty chat as
  one-click starter questions.
- **A split screen.** The chat fills the right half of the window. The left half has tabs for
  your chats, the analytics and the settings, so they are one click away without hiding the chat.
- **Keeps your chats.** Conversations are saved, so they survive a refresh or a restart.
- **Measured, not assumed.** A built-in evaluation measures answer quality against a fixed set of
  test questions, and an analytics page shows speed and quality over time.

On the computer it was developed on (an RTX 5070 Ti graphics card with 16 GB of memory), Memex
indexed **3,050 files into 42,743 passages in about 15 minutes**, not counting images, which take
about 0.2 seconds each to read. A typical answer is complete in **4 to 7 seconds**. See
[Performance](#performance) for details.

## Getting started

### Requirements

- **An NVIDIA graphics card with at least 8 GB of memory**, and a recent NVIDIA driver (570 or
  newer). The CUDA Toolkit is not needed: the PyTorch build Memex installs carries its own CUDA
  runtime.
- **16 GB of RAM** and **about 20 GB of free disk space** for the packages and models.
- **Windows 10/11 or 64-bit Linux** (tested on Ubuntu 22.04 and 24.04).
- **[Ollama](https://ollama.com)**, which runs the language model locally.
- **[uv](https://docs.astral.sh/uv/)**, which installs Python 3.12 and every package from the
  lockfile. Nothing else (no conda, no manual PyTorch install) is needed.

On Windows, the setup program below brings uv and installs Ollama for you, so only the first
three lines apply.

Check a computer before installing anything else. The check needs only Python, so it runs
before any package (or the multi-gigabyte PyTorch build) is downloaded:

```bash
uv run --no-project python utils/system_check.py   # or: python utils/system_check.py
```

Once Memex is installed, `uv run python main.py --doctor` runs the same check. Either way it reports the GPU, driver, RAM, disk space, operating system and Ollama, and recommends the
answer model the GPU can run: `qwen3:14b` with 16 GB or more, `qwen3:8b` with 12 GB, `qwen3:4b`
with 8 GB.

### Install on Windows

1. Download **[MemexSetup.exe](https://github.com/CaptainBlue793/Memex/releases/latest/download/MemexSetup.exe)**
   (about 60 MB) from the [latest release](https://github.com/CaptainBlue793/Memex/releases/latest).
   `SHA256SUMS.txt` next to it lets you check the download.
2. Run it. The setup program isn't code-signed yet, so Windows SmartScreen says *"Windows
   protected your PC"*. Click **More info**, then **Run anyway**. Setup never asks for admin
   rights: it installs for your account only.
3. Follow the screens:
   - **System check**: your GPU, driver, RAM, disk space, Windows version and Ollama.
     Anything that blocks the install says how to fix it, with *Check again*.
   - **Setup**: the recommended answer model for your GPU. You can pick a smaller, faster one.
   - **Location**: where the app goes (`%LOCALAPPDATA%\Programs\Memex`) and where your index and
     settings go (`%LOCALAPPDATA%\Memex\data`). They're kept apart, so updating or reinstalling
     never touches your index.
   - **Folders**: what Memex reads. *Documents* and *Desktop* are ticked; add any other folder.
4. Setup downloads about 14 GB in total: Python and its libraries, Ollama if it's missing, and the
   three models. Each part has its own progress bar. You can pause, and a failed download
   resumes with **Retry**.
5. On the last screen, choose the Start-menu and desktop shortcuts and **Launch Memex now**.
   Memex opens in your browser and starts reading the folders you chose.

<p align="center">
  <img src="images/diagrams/06-install.svg" alt="Installing on Windows: after the system check passes you choose the answer model, the app and data folders and the folders to read; setup then unpacks Memex, installs Python and its libraries, Ollama if missing, the three models, the settings and the shortcuts. Pause and Retry resume from the step that stopped; Cancel removes the app folder of a new install only; the data folder is never removed">
</p>

**Updating:** run a newer `MemexSetup.exe`. It finds the existing install, keeps your folders,
index and settings, and only downloads what changed.

**Uninstalling:** *Settings → Apps → Installed apps → Memex → Uninstall*. It removes the app
and its shortcuts, and asks whether to keep your index and settings (kept by default). Ollama
and its models stay, since other apps may use them; uninstall Ollama separately if you like.

**If setup stops you:**

| Message | What to do |
|---|---|
| No NVIDIA GPU | Memex needs an NVIDIA card with 8 GB or more; other GPUs aren't supported yet. |
| GPU memory under 8 GB | The smallest answer model needs 8 GB of GPU memory. |
| Driver too old | Update the driver from [nvidia.com/drivers](https://www.nvidia.com/drivers) (570 or newer), then *Check again*. No CUDA Toolkit is needed. |
| Not enough space (*Location* screen) | Free up space, or pick folders on another drive. |

A missing Ollama or less than 16 GB of RAM only shows a warning: setup installs Ollama for you,
and Memex runs with less RAM, just more slowly.

Once Memex is installed, the same check runs from its folder with
`.venv\Scripts\python main.py --doctor`.

### Install from source (Linux, or to work on Memex)

```bash
# 1. Install Python 3.12 and the packages (into .venv, from uv.lock)
uv sync

# 2. Download the answer model the doctor recommended
ollama pull qwen3:14b

# 3. Choose the folders to index (optional)
#    watch.directories in config.yaml is set to "~", your home folder.
#    Replace it with narrower folders, for example "~/Documents", if you prefer.
#    The embedding and re-ranking models download automatically on the first run.

# 4. Start Memex
uv run python main.py            # checks that everything is ready, then opens the app
uv run streamlit run ui/app.py   # starts the app directly, without the checks
```

On Windows, `memex.bat` does step 4 with a double-click.

### First run

Open <http://localhost:8501> in your browser (the Windows setup opens it for you). Memex asks you
to choose a language model and an embedding model (the Windows setup has already chosen them, so
this page is skipped), then shows a **Launch Index** button. When you click it, the chat opens and
Memex starts reading your files in the background. The Settings tab shows its progress, and a notice
explains that answers only cover the files read so far.

The first index takes a while. Later starts only read files that are new or have changed. Memex
remembers your models, so later visits open straight into the chat. To switch models, use
**Change models** in the Settings tab.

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

### The window

The window is split in two. The chat is on the right and stays there. The left half has three
tabs:

- **Chats**: your saved chats, **New chat**, **Delete this chat** and the search filters.
- **Analytics**: charts of the index, answer speed and retrieval quality.
- **Settings**: the models in use, the index and its progress, **Re-index files**, **Health
  check** and **Appearance**.

Memex opens on Settings. The arrow at the top of the left half hides it, giving the chat the whole
window.

### Asking questions

Type a question in the chat box. Memex searches your files, writes an answer from the passages
it found, and lists those passages beneath the answer. Numbers in the answer, such as `[2]`,
refer to the passages in that list. Follow-up questions can refer back to the conversation, for
example *"And what about the second one?"*. Memex rewrites them into complete questions before
searching.

An empty chat offers six starter questions, the ones people usually ask first when they try a
system like this: how many projects you have, what you have been working on lately, what kinds of
files you have, how many PDFs, where your resume is, and what Memex can do. Click one to ask it.

The **Search filters** in the Chats tab narrow the search to certain file types, folders or
modification dates. They keep applying while another tab is open, and a line above the chat box
says so.

### Finding a file

To find a file rather than its contents, ask for it by name, for example *"Where is my
passport_scan file?"* or *"Find the FrameSmith readme file"*. Memex answers from the file names
alone, without the language model, so the answer appears in under a second. Capital letters,
accents, spaces, underscores and hyphens do not matter, and a folder name can narrow the search.
This also finds files that contain no text, such as a photo. If no file name matches, Memex
searches the contents of your files instead.

### Questions about all your files

Some questions are about your files as a whole rather than what is inside them. A normal answer
reads the 8 best passages, so it cannot count across thousands of files and has no sense of time.
These questions are answered from the index itself instead, in under a second and without the
language model:

- **Projects.** *"How many projects do I have?"* lists every folder that holds a git repository
  or a project file such as `pyproject.toml` or `package.json`, the most recently changed first.
  A folder inside a project counts as part of it, and a watched folder such as your home folder
  never counts as a project. Click a project to open its folder.
- **Recent work.** *"What have I been working on lately?"* lists the files changed in the last
  14 days, grouped by project or folder. If nothing changed in that time, it lists the 10 files
  changed most recently.
- **Counts.** *"How many PDFs do I have?"* counts one type of file, photos and other files without
  text included, and names the folders most of them are in. *"What kinds of files do I have?"*
  gives the totals for every type.

All three respect the search filters.

### Opening a source

Every source under an answer is a button. Clicking it opens documents, images and web pages in
the program your computer normally uses for them. Code and configuration files are shown in
their folder instead, because on Windows, "opening" a `.py` or `.js` file runs it. The list of
file types that open directly is `OPENABLE` in `utils/open_file.py`.

### Saved chats

Every finished answer is saved together with its sources. A refresh or restart brings back your
most recent chat, and the Chats tab lists the earlier ones. **New chat** starts a conversation
without the earlier questions as context. **Delete this chat** asks for confirmation and then
removes the chat permanently.

### Appearance

Memex comes in a light and a dark theme, and follows the light or dark setting of Windows (or
GNOME on Linux). The **Appearance** switch in the Settings tab overrides it: *System*,
*Light* or *Dark*. Memex remembers the choice. The setup program and the uninstaller follow
the system setting.

### Analytics

<p align="center">
  <img src="images/screenshot-analytics.png" width="880" alt="The Analytics tab in the left half beside the chat: index growth, chunks by file type, answer times and retrieval quality">
</p>

<p align="center"><sub>A new index of 30 test files, so the growth chart shows a single point. The first answer's time includes loading the model.</sub></p>

The **Analytics** tab in the left half shows how the system performs:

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

<p align="center">
  <img src="images/diagrams/01-system-overview.svg" alt="System overview: files are watched, read, cut into passages and embedded with bge-m3 into ChromaDB and the SQLite manifest; questions go from the Streamlit chat page through the router, file finder and search with re-ranking to qwen3:14b in Ollama">
</p>

<sub>🟦 you and your files · 🟥 interface · 🟨 decides where a question goes · 🟩 processing · 🟪 uses an AI model · 🟧 stored on this computer</sub>
<br><sub>Icons mark the technology in each step: Streamlit for the interface, Hugging Face for the <code>bge</code> models, ChromaDB and SQLite for storage, and Ollama for <code>qwen3:14b</code>. The diagrams are drawn from the sources in <a href="docs/diagrams/"><code>docs/diagrams/</code></a>.</sub>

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
| `ui/` | `app.py`, `components.py` | The Streamlit interface: the chat, the left half's tabs and the sources |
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
  <img src="images/diagrams/02-indexing.svg" alt="Indexing a file: check the type and SHA-256 fingerprint, read the text, cut it into passages, embed them, then save new vectors to ChromaDB, passages and fingerprint to manifest.db, and delete the old vectors">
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
  <img src="images/diagrams/03-answering.svg" alt="Answering a question: the chat page routes the message, has qwen3:14b rewrite or split it if needed, searches each part with re-ranking, then streams an answer with citations">
</p>

### Opening the app

When Memex starts, it decides whether to show the setup page, wait for you to start indexing, or
open the chat straight away.

<p align="center">
  <img src="images/diagrams/04-startup.svg" alt="Opening the app: setup if the models are not ready, wait for Launch Index if nothing was indexed, otherwise open the chat while the index catches up">
</p>

### Data storage

All data is stored in the `data/` folder on your computer. The manifest database (`manifest.db`)
and ChromaDB together form the index. Both can be deleted, and Memex rebuilds them from your
files. Chats cannot be rebuilt, so they are kept in a separate database, `chats.db`. Each passage
in the manifest is linked to its vector in ChromaDB by a shared identifier, `chroma_id`.

<p align="center">
  <img src="images/diagrams/05-data-storage.svg" alt="Data storage: the files, chunks, keyword index, index runs and query log tables in manifest.db, the passage vectors in ChromaDB linked by chroma_id, and chats with their turns in chats.db">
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
re-indexing. While the cloud model is active, the footer of the left half changes from *"100%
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
uv run --group installer --group release pytest tests/ -q
```

The 1,053 tests take about three minutes (without the two groups, the setup wizard's tests are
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
- **Counting a file type gives the number and the main folders,** not the full list of files.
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
- [x] A split screen: the chat beside tabs for chats, analytics and settings
- [x] Starter questions about all your files: projects, recent work and counts

## About the name

The name comes from Vannevar Bush's 1945 essay *["As We May Think"](https://www.theatlantic.com/magazine/archive/1945/07/as-we-may-think/303881/)*,
which imagined the **memex**: a desk that would store everything its owner had read and let them
retrieve it by association rather than by index. It took eighty years and a language model, but
this project is a modest attempt at that idea.
