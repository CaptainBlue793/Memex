# Memex installer — design

*2026-12-20 · status: draft, awaiting approval*

## Intent

Today, running Memex means: create a conda env named `starGPU`, install a CUDA build of
torch by hand, install Ollama separately, pull `qwen3:14b`, and know that the GPU has
about 16 GB. That limits Memex to people who can rebuild the author's machine.

The goal is a **downloadable installer with a window** — the kind games use. You run
`MemexSetup.exe`. It shows what it found on your computer, recommends the model your
GPU can run, asks where to install, downloads everything with progress bars, and starts
Memex. No terminal, no conda, no reading `requirements.txt`.

## Who it's for

People with an NVIDIA graphics card who can read a short list of requirements. The
README and the installer's first screen list them before anything downloads.

## Goals

- One installer per platform: `MemexSetup.exe` (Windows 10/11) and an AppImage (Linux).
- Detects the machine, shows each check as OK / needs attention / blocking, and explains
  how to fix anything that blocks.
- Recommends an answer model by GPU memory and lets the user pick a smaller one.
- Installs without admin rights (per-user), into folders the user can change.
- Keeps the user's index and settings **apart from the app**, so reinstalling or
  updating never touches them.
- Downloads are resumable; a failed or cancelled install never leaves a half-working
  Memex behind.
- Shows up in Windows "Installed apps" with a working uninstaller that asks whether to
  keep the user's data.
- The same hardware check also runs from the app as `memex doctor`.

## Non-goals (v1)

- Macs, AMD/Intel GPUs, and computers without a GPU.
- A CPU-only mode or a smaller embedder.
- Automatic updates. Running a newer installer upgrades in place (and keeps data); an
  in-app "update available" notice can come later.
- Code signing. The README explains the SmartScreen warning and how to get past it.
- Installing the CUDA Toolkit — it is not needed (see Constraints).
- Using the Claude API as a way in for weaker machines. It stays an optional in-app
  setting; it does not lower the requirements, because the embedder still needs the GPU.

## Anti-goals (failure even if it "works")

- The installer sends anything off the machine other than the downloads themselves
  (no telemetry, no hardware report).
- It runs `sudo` or asks for admin rights behind the user's back.
- It installs on a machine that cannot run Memex and lets the user find out after a
  20 GB download.
- It overwrites or deletes an existing index on reinstall or upgrade.

## Constraints

**Requirements** (checked by the installer and `memex doctor`):

| Check | Pass | Fail behaviour |
|---|---|---|
| GPU | NVIDIA | Block, explain |
| GPU memory | ≥ 8 GB | Block below 8 GB |
| Driver | recent enough for PyTorch cu128 (believed 570+; **verify**) | Block, link to NVIDIA driver page |
| RAM | ≥ 16 GB | Warn (allow continue) |
| Free disk | ≥ ~20 GB on the chosen drives | Block |
| OS | Windows 10/11, or Linux x86_64 (tested: Ubuntu 22.04 / 24.04) | Block on others; other distros best-effort |
| Ollama | installed and reachable | Windows: install it. Linux: show the command, "Check again" |

- PyTorch's CUDA wheels and Ollama both ship their own CUDA runtime; only the NVIDIA
  **driver** is required.
- One torch build for everyone: cu128 (it also covers RTX 50-series / Blackwell).
- GPU detection uses `nvidia-smi` (installed with the driver), so the check needs only the
  Python standard library.

**Tiers** — only the answer model changes; the search models are the same everywhere,
so the embedder never changes and no index ever needs rebuilding because of the tier:

| GPU memory | Answer model | `num_ctx` (starting point, tune on hardware) |
|---|---|---|
| ≥ 16 GB | qwen3:14b | 12288 (today's value) |
| 12–15 GB | qwen3:8b | 8192 |
| 8–11 GB | qwen3:4b | 4096 |
| < 8 GB | — block — | — |

Search models for every tier: `BAAI/bge-m3` (embedder) and `BAAI/bge-reranker-v2-m3`.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (chosen)** | **Qt (PySide6) wizard in Python, packaged with PyInstaller** | One codebase for Windows and Linux; Qt stylesheets reproduce the Memex theme; detection code is shared with `memex doctor`. Costs a new library and a ~40 MB installer. |
| B | pywebview showing the HTML mockups | Mockups become the real UI almost verbatim, but Linux needs WebKitGTK installed — a prerequisite before the installer can even open. |
| C | Inno Setup | Most native Windows installer, but Windows-only, hard to theme dark or fill with live detection results; Linux would need a second installer. |

Chosen by the user: **A**.

## The design

### The wizard (approved mockup)

Classic setup wizard in the Memex "ink" theme: the colour tokens from `ui/styles.py`
(true-black ground, `--panel` step rail, turquoise `--accent-3` primary buttons,
gradient text on the screen title only, the app's green/amber/red status pills), Inter
for text, Fira Code for paths and versions, the Memex logo in the title bar and rail.
Mockup: `.superpowers/brainstorm/726-1797744928/content/installer-classic-memex.html`.

1. **Welcome** — README tagline; the requirements list. *Cancel / Next.*
2. **System check** — one row per check from the table above, each with a status pill.
   Any blocking row disables *Next* and shows how to fix it, with *Check again*.
3. **Setup** — the three answer models as cards (download size, memory needed), the
   recommended one pre-selected and labelled; tiers the GPU can't run are disabled. A
   line notes that the search models (~4.5 GB) are the same for everyone.
4. **Location** — *App and models* folder and *Your index and data* folder, each with
   *Browse…*; space needed vs. free. A read-only line shows where Ollama keeps the answer
   model (Ollama's own folder, which the installer does not move). *Back / Next.*
5. **What should Memex read?** — a checklist of folders: *Documents* and *Desktop*
   ticked by default, other common folders (Downloads, Pictures) unticked, *Add folder…*
   for any other, and an *Everything in my profile* option (today's `"~"` behaviour). A
   note says the list can be changed later and that Memex reads only what is ticked. A
   rough file count for the selection is shown if it can be computed quickly. *Back / Install.*
6. **Downloading** — one progress bar per part (Python and libraries, Ollama, answer
   model, embedder, reranker), overall size, speed and time left. *Pause / Cancel.*
7. **Finish** — ☑ desktop shortcut, ☑ Start-menu entry, ☑ launch Memex now. Text: Memex
   opens in the browser and starts reading the chosen folders. *Finish.*

The mockup shows six screens; screen 5 is new and follows the same layout (rail with
seven steps).

Defaults:

| | Windows | Linux |
|---|---|---|
| App and models | `%LOCALAPPDATA%\Programs\Memex` | `~/.local/share/memex/app` |
| Index and data | `%LOCALAPPDATA%\Memex\data` | `~/.local/share/memex/data` |

### What "Install" does

1. **Unpack the app.** The installer carries the Memex source for its own version (a zip
   built at release time from a git tag, without tests, eval, docs or `node_modules`) and
   extracts it into the app folder. No network needed for this step.
2. **Python and libraries.** The installer bundles `uv`. It installs Python 3.12 into the
   app folder and runs `uv sync --frozen` against the lockfile, with torch from the cu128
   index. uv's cache makes a retry fast.
3. **Ollama.** Windows: if missing, download the official installer and run it silently,
   then wait for `http://localhost:11434`. Linux: if missing, show the official install
   command and wait for *Check again* (the installer never runs `sudo`). If Ollama is
   installed but not running, start it.
4. **Models.** Run a small fetch script **inside the new environment** (so it can reuse
   `utils/model_manager.py`'s `OllamaManager.pull_model` and
   `EmbeddingManager.download_model`), which prints one JSON progress line per update;
   the wizard reads them and drives the bars. Hugging Face models go to
   `<app folder>/models` (via `HF_HOME`). Both Ollama and Hugging Face resume partial
   downloads.
5. **Settings.** Write `<data folder>/.env` with `OLLAMA_MODEL`, `EMBED_MODEL`,
   `RERANKER_MODEL` and `OLLAMA_NUM_CTX` for the chosen tier, and
   `<data folder>/settings.yaml` with `watch.directories` from screen 5. Because
   `ui/model_setup.py:saved_models_ready()` finds both models set and valid, the app
   skips its first-run model page.
6. **Shortcuts and registration.** Create a launcher that sets `MEMEX_HOME=<data folder>`
   and `HF_HOME`, then runs `main.py` with the app's Python (which keeps its existing
   pre-flight checks and starts Streamlit). Windows: Start-menu and desktop shortcuts, and
   an *Installed apps* entry under `HKCU\…\Uninstall` pointing at a copy of the installer
   run with `--uninstall`. Linux: a `.desktop` file in `~/.local/share/applications`.

A cancelled or failed install removes the app folder it created (never the data folder)
and says which step failed, with the log path. Re-running the installer on an existing
install upgrades it: same folders pre-filled, data untouched, steps whose result is
already present are skipped.

**Uninstall** removes the app folder, shortcuts and registration, then asks
*Keep your index and settings?* (default: keep). It does not uninstall Ollama or remove
Ollama's models; it says so and how to do it.

### Changes to Memex itself (before the installer)

1. **`MEMEX_HOME`.** When set, `storage.*` paths (`data/chroma`, `data/manifest.db`,
   `data/chunks`) and the `.env` that `save_model_config` writes resolve under it.
   When unset, today's behaviour (project-root `data/` and `.env`) is unchanged, so the
   development setup keeps working. The watcher must exclude `MEMEX_HOME` the way it
   already excludes `PROJECT_ROOT`.
2. **`OLLAMA_NUM_CTX`.** `agents/summarizer.py` reads `num_ctx` from config only; add the
   env override, like the existing `OLLAMA_MODEL`.
3. **Embedder lock.** Store the embedder's name and vector size with the index; on start,
   if they don't match the configured embedder, stop and offer to re-index. The first-run
   page's embedder picker only offers models that match an existing index.
   *As built (Part 1, agreed at plan review):* the name is recorded in `chroma/embedder.json`
   and a changed model triggers the app's existing automatic re-index, the same as a
   changed vector size; names compare case-insensitively. The installer never changes the
   embedder, so only a manual model switch rebuilds. The stop-and-ask screen is deferred.
4. **Packaging.** `pyproject.toml` + `uv.lock` replace `requirements.txt` as the source of
   truth (torch pinned to the cu128 index). Conda is no longer required; `memex.bat`
   becomes a thin `uv run main.py`.
5. **User settings overlay.** When `MEMEX_HOME` is set, `<MEMEX_HOME>/settings.yaml`
   (if present) is merged over `config.yaml`; v1 only needs `watch.directories` from it.
   `config.yaml` stays the defaults file and is never written by the installer, so an
   upgrade can replace it freely. (An in-app folder picker that edits the same file is a
   later step, not part of this work.)
6. **`memex doctor`.** `python main.py --doctor` prints the system check and the
   recommended tier. Its detection lives in one standard-library-only module (e.g.
   `utils/system_check.py`) that the installer bundles as-is.

### Where the code lives

- `utils/system_check.py` — detection + tier choice (stdlib only; shared).
- `installer/` — the Qt wizard (`app.py`, one module per screen, `theme.qss` generated
  from the `ui/styles.py` tokens), `fetch_models.py` (run inside the new env),
  `build.py` (PyInstaller, **onedir** inside the exe/AppImage wrapper so PySide6 stays
  dynamically linked under its LGPL licence), and its own `requirements` for the build.
- Release: a script builds the source zip from a tag, then the two installers; both are
  attached to a GitHub release. The README gets an *Install* section with requirements,
  download links and a *Troubleshooting* part keyed to `memex doctor` output.

### Testing

- Unit tests for `system_check`: `nvidia-smi` output fixtures (16/12/8/6 GB, missing
  binary, old driver, two GPUs → use the largest), tier choice, disk-space maths.
- Unit tests for the `MEMEX_HOME`, `OLLAMA_NUM_CTX` and embedder-lock changes; the
  existing 618 tests keep passing with `MEMEX_HOME` unset.
- Unit tests for the `settings.yaml` overlay (absent file, `watch.directories` override,
  unknown keys ignored).
- Wizard logic (screen order, blocking rules, folder selection, cancel/rollback, upgrade detection) tested
  without a display; the screens themselves checked by hand against the mockup.
- End-to-end on clean machines: Windows Sandbox / a fresh Windows VM, a fresh Ubuntu
  22.04 and 24.04, and a re-run over an existing install. Only a 16 GB card is available
  locally, so the 12 GB and 8 GB tiers need a tester or a rented GPU before release.

## Calls made by Claude (check these)

- RAM below 16 GB **warns** instead of blocking.
- On Linux the installer shows the Ollama install command instead of running it.
- The answer model stays in Ollama's own folder; only Hugging Face models go in the app folder.
- The app source is embedded in the installer (offline-capable, version-matched), not
  downloaded from GitHub at install time.
- Tier boundaries put 12–15 GB on qwen3:8b and 8–11 GB on qwen3:4b; the `num_ctx`
  values for those two tiers are starting points to tune.
- Uninstall keeps data by default.
- The folder screen comes after Location and carries the *Install* button; Documents and
  Desktop are ticked by default.
- Chosen folders live in `<data folder>/settings.yaml` merged over `config.yaml`, rather
  than the installer editing `config.yaml`.

## Left to the builder

- Exact silent-install flags for the Ollama Windows installer, and the minimum driver
  version for cu128 — verify, don't assume.
- Download-size figures shown in the wizard (read from the registry/Hub at runtime where
  possible rather than hard-coded).
- Whether the launcher hides the console window on Windows.
- Log format and location (inside the data folder).
