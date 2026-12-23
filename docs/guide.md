# Memex Guide

Everything about installing, setting up and using Memex. For a short introduction, see the
[README](../README.md). For how it is built, see [How Memex works](how-it-works.md).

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
  <img src="../images/diagrams/06-install.svg" alt="Installing on Windows: after the system check passes you choose the answer model, the app and data folders and the folders to read; setup then unpacks Memex, installs Python and its libraries, Ollama if missing, the three models, the settings and the shortcuts. Pause and Retry resume from the step that stopped; Cancel removes the app folder of a new install only; the data folder is never removed">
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
**Change Models** in the Settings tab.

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

The window is split 40/60. The chat is on the right, in the larger part, and stays there. The left
panel has three tabs:

- **Chats**: your saved chats, **New Chat**, **Delete This Chat** and the search filters.
- **Analytics**: charts of the index, answer speed and retrieval quality.
- **Settings**: the models in use, the index and its progress, **Re-index Files**, **Health
  Check** and **Appearance**.

Memex opens on Settings. The arrow at the top of the left panel hides it, giving the chat the
whole window.

### Asking questions

Type a question in the chat box. Memex searches your files, writes an answer from the passages
it found, and lists those passages beneath the answer. Numbers in the answer, such as `[2]`,
refer to the passages in that list. Follow-up questions can refer back to the conversation, for
example *"And what about the second one?"*. Memex rewrites them into complete questions before
searching.

An empty chat offers six starter questions, the ones people usually ask first when they try a
system like this: how many projects you have, what you have been working on lately, what kinds of
files you have, how many PDFs, where your resume is, and what Memex can do. Click one to ask it.

The **Search Filters** in the Chats tab narrow the search to certain file types, folders or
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
most recent chat, and the Chats tab lists the earlier ones. **New Chat** starts a conversation
without the earlier questions as context. **Delete This Chat** asks for confirmation and then
removes the chat permanently.

### Appearance

Memex comes in a light and a dark theme, and follows the light or dark setting of Windows (or
GNOME on Linux). The **Appearance** switch in the Settings tab overrides it: *System*,
*Light* or *Dark*. Memex remembers the choice. The setup program and the uninstaller follow
the system setting.

### Analytics

<p align="center">
  <img src="../images/screenshot-analytics.png" width="880" alt="The Analytics tab in the left panel beside the chat: index growth, chunks by file type, answer times and retrieval quality">
</p>

<p align="center"><sub>A new index of 23 test files, so the growth chart shows a single point.</sub></p>

The **Analytics** tab in the left panel shows how the system performs:

- **Index Growth** shows how many passages have been indexed over time, and which file types
  they come from.
- **Query Latency** shows, for each question, how long the first word and the finished answer
  took.
- **Retrieval Quality** shows the result of every saved evaluation run next to the re-ranker's
  confidence in its best passage for each question asked in the app. The evaluation is the real
  measure. The confidence is only an indication, because questions asked in the app have no
  known correct answer, and the page says so. Results from different sets of test questions are
  never combined into one trend line.

The log behind these charts stores timings and scores only. It never stores the question or the
answer.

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
