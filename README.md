<div align="center">

<img src="images/logo.png" width="96" alt="Memex logo">

# Memex

**Ask questions about your own files. Get answers that show their sources. Everything runs on your computer.**

<a href="https://github.com/CaptainBlue793/Memex/releases/latest/download/MemexSetup.exe"><b>⬇ Download Memex For Windows</b></a>

<sub>Needs an NVIDIA graphics card with 8 GB or more · <a href="docs/guide.md">Guide</a> · <a href="docs/how-it-works.md">How It Works</a></sub>

</div>

<p align="center">
  <img src="images/screenshot-chat.png" width="880" alt="Memex answering a question from a folder of notes, with a numbered citation and the source files below the answer">
</p>

## What It Does

Memex reads the files in the folders you choose. You ask a question in plain English, and it
answers from those files.

- **Shows its sources.** Every answer lists the files it came from. Click one to open it.
- **Stays private.** Your files, questions and answers stay on your computer, unless you turn on
  the optional cloud model.
- **Reads most files.** PDFs, Word, PowerPoint, Excel, notebooks, notes, code, and text inside
  images and scans.
- **Keeps up.** New and changed files are added automatically.
- **Answers quickly.** Usually in 4 to 7 seconds on a 16 GB graphics card.

## Things To Ask

| You Want To | Ask |
|---|---|
| Find a fact | *"What was the rent in 2024?"* |
| Compare two things | *"What was the rent in 2023 and in 2024?"* |
| Find a file | *"Where is my resume file?"* |
| See recent work | *"What have I been working on lately?"* |
| Count files | *"How many PDFs do I have?"* |

## Install On Windows

You need Windows 10 or 11, an NVIDIA graphics card with 8 GB or more, 16 GB of RAM and about
20 GB of free space.

1. Download **[MemexSetup.exe](https://github.com/CaptainBlue793/Memex/releases/latest/download/MemexSetup.exe)** and run it.
2. If Windows says *"Windows protected your PC"*, click **More info**, then **Run anyway**. This
   appears because the setup program isn't code-signed yet.
3. Choose the folders Memex may read, then let setup download the rest (about 14 GB).

Memex then opens in your browser and starts reading. You can ask questions while it works.

<p align="center">
  <img src="images/diagrams/06-install.svg" alt="Installing on Windows: after the system check passes you choose the answer model, the app and data folders and the folders to read; setup then unpacks Memex, installs Python and its libraries, Ollama if missing, the three models, the settings and the shortcuts. Pause and Retry resume from the step that stopped; Cancel removes the app folder of a new install only; the data folder is never removed">
</p>

To update, run the newer `MemexSetup.exe`. Your index and settings are kept. If setup stops with
a message, see [the guide](docs/guide.md#install-on-windows).

## Install On Linux, Or From Source

Install [Ollama](https://ollama.com) and [uv](https://docs.astral.sh/uv/), then run:

```bash
git clone https://github.com/CaptainBlue793/Memex.git
cd Memex
uv sync                    # installs Python 3.12 and the packages
ollama pull qwen3:14b      # the answer model, for 16 GB cards
uv run python main.py      # opens Memex at http://localhost:8501
```

With 12 GB of graphics memory use `qwen3:8b`, and with 8 GB use `qwen3:4b`. Memex reads your
whole home folder unless you [choose other folders](docs/guide.md#configuration) in `config.yaml`.

## How It Works

<p align="center">
  <img src="images/diagrams/01-system-overview.svg" alt="System overview: files are watched, read, cut into passages and embedded with bge-m3 into ChromaDB and the SQLite manifest; questions go from the Streamlit chat page through the router, file finder and search with re-ranking to qwen3:14b in Ollama">
</p>

<p align="center"><sub>🟦 you and your files · 🟥 interface · 🟨 decides where a question goes · 🟩 processing · 🟪 uses an AI model · 🟧 stored on this computer</sub></p>

1. **Read.** Memex cuts your files into short passages and stores them in a searchable index.
2. **Search.** It finds the passages that best match your question, by meaning and by keyword.
3. **Answer.** A language model on your computer writes the answer from those passages only.

### Reading A File

Each file is read, cut into passages and saved. Files that haven't changed are skipped.

<p align="center">
  <img src="images/diagrams/02-indexing.svg" alt="Indexing a file: check the type and SHA-256 fingerprint, read the text, cut it into passages, embed them, then save new vectors to ChromaDB, passages and fingerprint to manifest.db, and delete the old vectors">
</p>

### Answering A Question

Memex works out what you're asking, searches for the best passages, and writes the answer with its
sources.

<p align="center">
  <img src="images/diagrams/03-answering.svg" alt="Answering a question: the chat page routes the message, has qwen3:14b rewrite or split it if needed, searches each part with re-ranking, then streams an answer with citations">
</p>

### Opening The App

Memex shows setup if a model is missing, waits for your click before the first index, and otherwise
opens straight into the chat.

<p align="center">
  <img src="images/diagrams/04-startup.svg" alt="Opening the app: setup if the models are not ready, wait for Launch Index if nothing was indexed, otherwise open the chat while the index catches up">
</p>

### Where Your Data Is Stored

Everything is kept in one folder on your computer. The index can be rebuilt from your files; your
chats are kept separately.

<p align="center">
  <img src="images/diagrams/05-data-storage.svg" alt="Data storage: the files, chunks, keyword index, index runs and query log tables in manifest.db, the passage vectors in ChromaDB linked by chroma_id, and chats with their turns in chats.db">
</p>

### Built With

Python, LangGraph, ChromaDB, Ollama and Streamlit. On Memex's 45 built-in test
questions, the right file comes first 97.8% of the time.
[How Memex works](docs/how-it-works.md) has the full design, the measurements and the tests.

## Privacy

- Everything runs on your computer, and only your computer can open the app.
- Password and key files, such as `.env` files and the `.ssh` folder, are never read.
- Saved chats and the index are not encrypted.
- You can choose to have Claude write the answers instead. Your question and the matching
  passages are then sent to Anthropic, and the app says so. This is off by default.

## Good To Know

- Questions search all your files. You can't yet ask for a summary of one named file.
- Password-protected Office files and the old `.doc`, `.xls` and `.ppt` formats are not read.
- Some folder names, such as `data` and `tmp`, are always skipped.

The [guide](docs/guide.md#known-limitations) has the full list.

## About The Name

In 1945, Vannevar Bush imagined the **memex**: a desk that would store everything its owner had
read and help them find it again. His essay is
*["As We May Think"](https://www.theatlantic.com/magazine/archive/1945/07/as-we-may-think/303881/)*.

## Licence

Memex is free to use, change and share under the [MIT licence](LICENSE).
