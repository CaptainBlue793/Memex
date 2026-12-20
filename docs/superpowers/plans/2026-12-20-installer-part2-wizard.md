# Installer Part 2 — The Setup Wizard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Qt setup wizard, run from source as `uv run --group installer python -m installer`, that checks the machine, takes the user's choices on seven screens, and really installs Memex: unpacks the app, builds its Python environment, makes sure Ollama runs, downloads the models with progress, writes settings, creates shortcuts, and registers an uninstaller.

**Architecture:** Three layers, each testable on its own:
- **Pure logic, no Qt:** `installer/choices.py` (defaults, sizes, settings files, install record), `installer/wizard.py` (screen order and what blocks *Next*), and `installer/runner.py` + `installer/steps.py` (the install engine, with cancel, pause/resume and rollback). All are tested with fakes and temporary folders.
- **App-side helper:** `utils/fetch_models.py` runs *inside the newly built environment*. It downloads the models and prints JSON progress lines, which the engine reads.
- **Qt UI:** `installer/ui/` holds the window, the seven pages and a worker thread. It only calls into the pure layers, and is tested with pytest-qt in offscreen mode.

**Tech Stack:** Python 3.12, PySide6 (dependency group `installer`), pytest-qt, uv (subprocess), Ollama HTTP API, huggingface_hub, winreg / PowerShell (Windows), `.desktop` files (Linux).

**Spec:** `docs/superpowers/specs/2026-12-20-installer-design.md` (sections "The wizard", "What Install does", "Where the code lives"). Approved screens: `docs/installer-mockup/screens.html`.

**Series:** Part 2 of 3. Part 1 (app readiness) is merged. **Part 3** covers:
- freezing with PyInstaller into `MemexSetup.exe` / AppImage (bundling uv and the payload);
- the frozen uninstaller copying itself out of the app folder before deleting it;
- verifying Ollama's silent-install switches;
- clean-machine tests and the release.

## Global Constraints

- **Imports.** The installer imports nothing from the Memex app except `utils/system_check.py`, which is standard-library-only. `utils/fetch_models.py` is app code: it runs only in the installed app's own environment, never in the installer's process.
- **Test runs.** The main suite (`uv run pytest`) must keep passing without PySide6. Every Qt test module starts with `pytest.importorskip("PySide6")`, and Qt-free modules never import PySide6. Installer tests run with `uv run --group installer pytest tests/installer -q`.
- **Platforms.** Windows 10/11 and Linux x86_64. Platform-specific code takes a `system: str` parameter (`"Windows"` / `"Linux"`, the values of `platform.system()`), so both branches are unit-tested on this Windows machine.
- **Folders:**

  | | Windows | Linux |
  |---|---|---|
  | App | `%LOCALAPPDATA%\Programs\Memex` | `~/.local/share/memex/app` |
  | Data | `%LOCALAPPDATA%\Memex\data` | `~/.local/share/memex/data` |

  The app folder holds the source, `.venv`, `python/` (uv-managed Python), `models/` (`HF_HOME`) and `install.json`.
- **Downloads.**
  - The answer model goes to Ollama's own folder; the installer never moves it.
  - Models: `system_check.TIERS` decides the answer model, and the search models are `system_check.EMBED_MODEL` / `RERANKER_MODEL`.
- **Writes.**
  - Settings: `<data>/.env` gets `OLLAMA_MODEL`, `EMBED_MODEL`, `RERANKER_MODEL` and `OLLAMA_NUM_CTX`; every other key already in it, such as `ANTHROPIC_API_KEY`, is kept. `<data>/settings.yaml` gets `watch.directories`.
  - Admin rights: never required, and `sudo` is never run.
  - Network: nothing is sent off the machine except the downloads themselves.
- **Upgrades and failures:**
  - A cancel or failure deletes the app folder **only if this run created it**, and never touches the data folder.
  - Re-running over an existing install keeps `.venv`, `python/`, `models/` and the data folder.
- **Theme.** Colours come from the tokens in `ui/styles.py`, and a test catches drift. The page title alone gets the turquoise gradient; buttons and bars are flat `--accent-3` / `--accent-4`.
- **Commits** end with the session's `Co-Authored-By` / `Claude-Session` lines.

## Review Focus

1. **Cancelling halfway through an upgrade.** The user re-runs the installer over a working install and cancels during the model download. The app folder, `.venv`, models and data must all survive, so the old Memex still starts. → Task 4 `test_cancel_during_upgrade_keeps_the_existing_install`.
2. **An existing `.env` with the user's own keys.** `ANTHROPIC_API_KEY`, `LLM_PROVIDER` and comments must survive reinstalling; only the four model keys change. → Task 2 `test_env_update_keeps_other_keys_and_comments`.
3. **Paths with spaces and non-ASCII characters** (`C:\Users\Zoë Smith\…`). The launcher scripts, `.desktop` `Exec=` line, uninstall command and subprocess calls must quote them correctly. → Task 6 `test_launchers_quote_paths_with_spaces`.
4. **Ollama installed but not running** (after a reboot, the tray app closed). The installer starts it instead of downloading and reinstalling it, and waits for it to answer. → Task 5 `test_installed_but_stopped_ollama_is_started_not_reinstalled`.
5. **A download that stalls or a network that drops** while fetching the models. The step fails with a message naming the model and suggesting *Retry*; Retry resumes from that step without redoing `uv sync`. → Task 4 `test_failed_step_can_be_retried_from_where_it_stopped`.

---

### Task 1: Installer skeleton, dependency group, and the app payload

**Files:**
- Create: `installer/__init__.py` (`__version__ = "0.1.0"`, matching `pyproject.toml`), `installer/make_payload.py`, `tests/installer/__init__.py`, `tests/installer/conftest.py`, `tests/installer/test_payload.py`
- Modify: `pyproject.toml` (add the dependency group), `uv.lock`, `.gitignore` (`installer/build/`)

**Interfaces:**
- Produces:
  - `[dependency-groups] installer = ["PySide6>=6.8", "pytest-qt>=4.4"]`
  - `PAYLOAD_EXCLUDES: tuple[str, ...] = ("tests", "eval", "docs", "installer", "images", ".github", "memex.bat")`. Screenshots and diagrams aren't needed to run Memex; `images/brain.png` is the one exception, because `config.yaml` names it, so it is re-included explicitly.
  - `build_payload(out: Path, ref: str = "HEAD") -> Path`. It runs `git archive --format=zip -o <out> <ref> -- . ":(exclude)<each>" "images/brain.png"` from the repo root and returns `out`. Default out: `installer/build/memex-src.zip`.
  - `payload_files(zip_path: Path) -> list[str]`: the file names in the zip, `/`-separated.
- `tests/installer/conftest.py` sets `os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")`, and has an autouse fixture that deletes `MEMEX_HOME` and `OLLAMA_NUM_CTX` from the environment (this also fixes Part 1's deferred minor for this folder).

- [ ] **Step 1: Write the failing tests.**
  - `test_payload_has_what_memex_needs_to_run`: build the payload into `tmp_path`, then assert that `main.py`, `config.yaml`, `pyproject.toml`, `uv.lock`, `utils/system_check.py`, `ui/app.py`, `ui/static/fonts/InterVariable.woff2` and `images/brain.png` are in `payload_files(...)`.
  - `test_payload_leaves_out_development_files`: no name starts with `tests/`, `eval/`, `docs/` or `installer/`, and `images/screenshot-chat.png` is absent.
- [ ] **Step 2: Run them and confirm they fail.** Run `uv run --group installer pytest tests/installer/test_payload.py -q`. Expected: FAIL (`ModuleNotFoundError: installer`). The first run also installs PySide6 into `.venv`.
- [ ] **Step 3: Implement.** Add the group and run `uv lock`. Expected: PySide6 resolves, and `torch` is still `2.11.0+cu128`.
- [ ] **Step 4: Run the tests (they should pass), then the main suite.** Main suite: `uv run pytest -q`. Expected: 681 passed, and nothing in `tests/installer` errors when PySide6 is absent. Check the second part with `uv run --no-group installer pytest tests/installer -q`: there should be skips, not errors.
- [ ] **Step 5: Commit.** Message: "Start the installer package and build the app payload from git".

---

### Task 2: Choices, sizes, settings files, and the install record (`installer/choices.py`)

**Files:**
- Create: `installer/choices.py`, `tests/installer/test_choices.py`

**Interfaces:**
- Consumes: `utils.system_check.Tier`, `TIERS`, `EMBED_MODEL` and `RERANKER_MODEL`.
- Produces:

```python
@dataclass
class InstallChoices:
    tier: Tier
    app_dir: Path
    data_dir: Path
    folders: list[str]            # as written to settings.yaml, e.g. "~/Documents" or an absolute path
    desktop_shortcut: bool = True
    start_menu: bool = True       # Linux: the applications-menu .desktop entry
    launch_now: bool = True

def default_dirs(system: str, env: Mapping[str, str] | None = None) -> tuple[Path, Path]   # (app, data)
def default_folders(home: Path) -> list[tuple[str, Path, bool]]
    # (label, path, ticked): Documents ✓, Desktop ✓, Downloads ✗, Pictures ✗; only those that exist
EVERYTHING = "~"                  # the "Everything in my profile" choice
SIZES_GB: dict[str, float]        # "python", "embedder", "reranker", and one per tier llm
def space_needed_gb(tier: Tier, *, upgrade: bool = False) -> float
    # app folder + models; the llm counts against Ollama's drive (returned separately below)
def space_by_drive(choices: InstallChoices, ollama_models: Path) -> dict[Path, float]
    # drive anchor → GB needed there
def update_env(existing: str, values: dict[str, str]) -> str
    # replace or append KEY=value lines; keep every other line, comments included
def model_env(tier: Tier) -> dict[str, str]
    # OLLAMA_MODEL, EMBED_MODEL, RERANKER_MODEL, OLLAMA_NUM_CTX
def update_settings(existing: str, folders: list[str]) -> str
    # YAML text with watch.directories = folders; other top-level keys kept

@dataclass
class InstallRecord:
    version: str; data_dir: str; tier: str; files: list[str]; installed_at: str
def read_record(app_dir: Path) -> InstallRecord | None       # <app>/install.json; None if missing or broken
def write_record(app_dir: Path, record: InstallRecord) -> None
def ollama_models_dir(system: str, env: Mapping[str, str] | None = None) -> Path
    # OLLAMA_MODELS if set, else ~/.ollama/models
```

- [ ] **Step 1: Write the failing tests:**
  - `test_default_dirs_per_platform`: Windows with `LOCALAPPDATA=C:\L` gives `C:\L\Programs\Memex` and `C:\L\Memex\data`; Linux with `HOME=/h` gives `/h/.local/share/memex/app` and `/h/.local/share/memex/data`.
  - `test_default_folders_tick_documents_and_desktop`: use a `tmp_path` home containing Documents, Desktop and Downloads (no Pictures). Expect three entries, of which only Documents and Desktop are ticked.
  - `test_env_update_keeps_other_keys_and_comments`: starting from `"# mine\nANTHROPIC_API_KEY=sk-x\nOLLAMA_MODEL=old\n"`, updating with `model_env(TIERS[1])` keeps the comment and the key, sets `OLLAMA_MODEL=qwen3:8b`, and adds `OLLAMA_NUM_CTX=8192` exactly once.
  - `test_settings_update_replaces_only_the_folders`: existing `"watch:\n  directories: [\"~\"]\nother: 1\n"`, updated to `["~/Documents"]`, parses to `{"watch": {"directories": ["~/Documents"]}, "other": 1}`. Parse with `yaml` in the test; the installer itself may use `json`-compatible YAML output, so no PyYAML dependency is needed in the installer (see Step 3).
  - `test_record_round_trip_and_broken_record`: writing a record and reading it back gives the same record; a broken `install.json` gives `None`.
  - `test_space_by_drive_splits_app_and_ollama`: app and Ollama folders on different anchors give two entries; on the same anchor, one entry with the sum.
- [ ] **Step 2: Run them and confirm they fail.** Run `uv run --group installer pytest tests/installer/test_choices.py -q`. Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement.**
  - `update_settings` writes YAML by hand: one `watch:` block, `directories:` as a list of double-quoted, JSON-escaped strings (JSON strings are valid YAML). It keeps other top-level blocks by copying every line outside the old `watch:` block. That way the installer needs no PyYAML.
  - Fill in `SIZES_GB` from real measurements on this machine: the size of `.venv` + `python/` after `uv sync`, the `BAAI/bge-m3` and reranker snapshots in the Hugging Face cache, and `ollama list` for the three LLMs (pull qwen3:8b/4b sizes from ollama.com if they aren't installed). Round each up to 0.5 GB, and note the measurement date in a comment.
- [ ] **Step 4: Run the tests.** Same command; expected: all pass.
- [ ] **Step 5: Commit.** Message: "Add install choices, sizes, settings files and the install record".

---

### Task 3: Model downloads with byte progress (`utils/fetch_models.py`, app side)

**Files:**
- Create: `utils/fetch_models.py`, `tests/test_fetch_models.py` (part of the main suite; no Qt)

**Interfaces:**
- Produces:
  - **CLI:** `python -m utils.fetch_models <key> --model NAME [--ollama-host URL]`, where `key ∈ {"llm","embedder","reranker"}`. It prints one JSON object per line to stdout, flushing each line, and exits 0 on success or 1 on failure:
    - `{"event": "progress", "done": int, "total": int}`. `total` is 0 when unknown.
    - `{"event": "done"}`
    - `{"event": "error", "message": str}`
  - `pull_progress(lines: Iterable[dict]) -> Iterator[tuple[int, int]]` (pure). It sums `completed` / `total` over the distinct `digest`s seen so far in Ollama's `/api/pull` stream, and yields `(done, total)` on every line carrying bytes. A line containing `"error"` raises `RuntimeError(message)`.
  - `pull_ollama(model: str, host: str, emit: Callable[[dict], None]) -> None`. It streams `POST {host}/api/pull` with `{"model": model, "stream": true}` using `urllib.request` (the app env has `requests`, but `urllib` keeps it simple), with a read timeout of 60 s between lines. A stall raises `TimeoutError`, which surfaces as the error event.
  - `hf_expected_bytes(repo: str) -> int`. It sums `HfApi().model_info(repo, files_metadata=True).siblings` sizes, skipping paths that start with `onnx/` or `openvino/` or end in `.onnx` / `.onnx_data`. It returns 0 on any error.
  - `fetch_hf(key: str, repo: str, emit) -> None`. The download runs on a worker thread: `SentenceTransformer(repo, device="cpu")` for the embedder, `CrossEncoder(repo, device="cpu")` for the reranker, which is the same code path the app uses, so exactly the files it needs land in `HF_HOME`. Meanwhile the main thread emits progress every 0.5 s. `done` is the byte size of `$HF_HOME/hub/models--<org>--<name>/` (blobs, including `.incomplete` files), capped at 99% of `total` until the load finishes.

- [ ] **Step 1: Write the failing tests:**
  - `test_pull_progress_sums_layers`: feed a fake stream with two digests whose completed counts grow, then a `{"status":"success"}` line. The last yielded value is `(a+b, A+B)`.
  - `test_pull_error_line_raises`: a line `{"error":"pull model manifest: file does not exist"}` raises `RuntimeError` with that text.
  - `test_cli_reports_an_unreachable_ollama_as_an_error`: run `main(["llm", "--model", "qwen3:4b", "--ollama-host", "http://127.0.0.1:9"])`. It returns 1, and the last captured stdout line parses to `{"event":"error", ...}`.
  - `test_pull_against_a_fake_server`: reuse the local HTTP fake-server pattern from `tests/test_ollama_llm.py`. The server streams three NDJSON lines; the emitted events end with `done` and include a progress event with `total > 0`.
  - `test_hf_expected_bytes_skips_onnx`: patch `HfApi.model_info` to return siblings `pytorch_model.bin` (10), `onnx/model.onnx` (99) and `config.json` (1). The result is 11.
- [ ] **Step 2: Run them and confirm they fail.** Run `uv run pytest tests/test_fetch_models.py -q`. Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement** as specified.
- [ ] **Step 4: Run the tests, then the main suite.** Run `uv run pytest tests/test_fetch_models.py -q` (expected: pass), then `uv run pytest -q`.
- [ ] **Step 5: Commit.** Message: "Download the models with byte progress for the installer".

---

### Task 4: The install engine (`installer/runner.py`, `installer/steps.py`)

**Files:**
- Create: `installer/runner.py`, `installer/steps.py`, `tests/installer/test_runner.py`

**Interfaces:**
- Consumes: Task 2 (`InstallChoices`, `model_env`, `update_env`, `update_settings`, `read_record` / `write_record`) and Task 3's CLI protocol.
- Produces (`runner.py`):

```python
STEP_KEYS = ("unpack", "python", "ollama", "llm", "embedder", "reranker", "settings", "shortcuts")
BAR_STEPS = ("python", "ollama", "llm", "embedder", "reranker")   # the five progress bars on screen 6
STEP_LABELS: dict[str, str]   # "python" → "Python and libraries", "llm" → the model name, …

class Reporter(Protocol):
    def step_started(self, key: str) -> None: ...
    def progress(self, key: str, done: int, total: int) -> None: ...   # total 0 = indeterminate
    def detail(self, key: str, text: str) -> None: ...                 # latest output line, for the status text
    def step_finished(self, key: str) -> None: ...

@dataclass
class InstallResult:
    status: str                  # "done" | "cancelled" | "paused" | "failed"
    step: str | None = None      # where it stopped
    message: str = ""

@dataclass
class Context:
    choices: InstallChoices
    payload: Path
    uv: Path
    system: str
    reporter: Reporter
    cancel: threading.Event
    created_app_dir: bool        # set by run_install before the first step
    run: Callable[..., int] = run_streaming   # injectable for tests

def run_streaming(cmd: list[str], *, env: dict[str, str], cwd: Path | None,
                  cancel: threading.Event, on_line: Callable[[str], None]) -> int
    # Popen with stdout+stderr merged, text mode, utf-8 errors="replace";
    # on cancel: terminate, wait 5 s, then kill; returns the exit code (-1 if cancelled)

def run_install(ctx: Context, *, start_at: str | None = None,
                steps: Mapping[str, Callable[[Context], None]] | None = None) -> InstallResult
    # Runs STEP_KEYS in order from start_at, using steps.STEPS by default.
    # A step raising StepError(message) → "failed"; cancel set → "cancelled" (or "paused" if ctx.pause is set).
    # rollback() runs only for "cancelled" and "failed" with created_app_dir=True; never for "paused".

def rollback(ctx: Context) -> None    # removes choices.app_dir if created_app_dir; never data_dir
class StepError(Exception): ...
```

- `Context` also carries `pause: threading.Event`. The UI's Pause button sets both `pause` and `cancel`; Resume calls `run_install(ctx, start_at=result.step)` with fresh events.
- Produces (`steps.py`): `STEPS: dict[str, Callable[[Context], None]]`, one function per key.
  - **`unpack`:** Extract the payload into `app_dir`. On an upgrade, delete only the files in the old `InstallRecord.files` that aren't in the new payload. Never touch `.venv/`, `python/`, `models/` or `install.json`.
  - **`python`:** Run `uv sync --frozen --no-dev` in `app_dir`, with `UV_PYTHON_INSTALL_DIR=<app>/python` and `UV_PROJECT_ENVIRONMENT=<app>/.venv`. Progress is indeterminate, with the detail text taken from uv's output lines.
  - **`ollama`:** Delegates to Task 5's `ensure_ollama`.
  - **`llm`, `embedder`, `reranker`:** Run `<app>/.venv/<Scripts|bin>/python -m utils.fetch_models <key> --model …`, with `HF_HOME=<app>/models`. Parse the JSON lines into reporter calls; an error event or non-zero exit raises `StepError(f"Couldn't download {model}: {message}. Check your connection and press Retry.")`.
  - **`settings`:** `update_env` / `update_settings` on `<data>/.env` and `<data>/settings.yaml`, creating `data_dir`.
  - **`shortcuts`:** Delegates to Task 6, then writes `install.json`.
- Each step calls `reporter.step_started` / `step_finished` itself.

- [ ] **Step 1: Write the failing tests.** Use a fake `run` that records commands and plays canned output, a recording reporter, a payload zip built in `tmp_path` with three files, and fake `ensure_ollama` / desktop functions patched in:
  - `test_fresh_install_runs_every_step_in_order`: the reporter's `step_started` keys equal `STEP_KEYS`. `uv sync` is called with `UV_PYTHON_INSTALL_DIR` under the app folder. `<data>/.env` contains `OLLAMA_MODEL=qwen3:14b`, and `install.json` exists.
  - `test_cancel_on_fresh_install_removes_only_the_app_folder`: the fake `run` sets `cancel` during the `llm` step. The result is `cancelled`, `app_dir` is gone, and `data_dir` is untouched.
  - `test_cancel_during_upgrade_keeps_the_existing_install`: pre-create `app_dir` with `.venv/x`, `models/y` and an `install.json`, then cancel in `llm`. Everything pre-existing is still there.
  - `test_failed_step_can_be_retried_from_where_it_stopped`: the fake `fetch_models` exits 1 with an error event on `embedder`. The result is `failed` at `embedder`, with a message containing "Retry". Then `run_install(start_at="embedder")` with a working fake runs no `uv sync` and finishes `done`.
  - `test_pause_keeps_everything_and_resumes`: setting `pause` + `cancel` in `llm` gives `paused`, with nothing removed even on a fresh install.
  - `test_upgrade_removes_files_dropped_from_the_payload`: the old record lists `old.py`, which the new payload lacks. After `unpack`, `old.py` is gone and `.venv/x` remains.
  - `test_run_streaming_kills_on_cancel`: a real `sys.executable -c "import time; print('hi', flush=True); time.sleep(60)"` with cancel set after the first line returns -1 within 10 s.
- [ ] **Step 2: Run them and confirm they fail.** Run `uv run --group installer pytest tests/installer/test_runner.py -q`. Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement** as specified.
- [ ] **Step 4: Run the tests.** Same command; expected: all pass.
- [ ] **Step 5: Commit.** Message: "Add the install engine: steps, cancel, pause, retry and rollback".

---

### Task 5: Make sure Ollama runs (`installer/ollama_setup.py`)

**Files:**
- Create: `installer/ollama_setup.py`, `tests/installer/test_ollama_setup.py`

**Interfaces:**
- Consumes: `utils.system_check.ollama_reachable`
- Produces:

```python
OLLAMA_WINDOWS_URL = "https://ollama.com/download/OllamaSetup.exe"
SILENT_ARGS = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"]   # Inno Setup switches; verified on a clean machine in Part 3
def find_ollama(system: str, env: Mapping[str, str] | None = None) -> Path | None
    # Windows: %LOCALAPPDATA%\Programs\Ollama\ollama app.exe, else `ollama` on PATH; Linux: `ollama` on PATH
def ensure_ollama(ctx: Context, *, reachable=ollama_reachable, download=_download, start=_start_detached,
                  wait_s: float = 60.0) -> None
```

- Order:
  1. If Ollama is reachable, the step is done.
  2. If it's installed, start it detached (Windows: `ollama app.exe`; Linux: `ollama serve`), then wait for it to answer.
  3. On Windows, if it isn't installed: download the setup file into a temp folder with byte progress (`progress("ollama", …)`), run it with `SILENT_ARGS` via `ctx.run`, start it, and wait.
  4. On Linux, if it isn't installed: raise `StepError("Ollama isn't installed. Install it with: curl -fsSL https://ollama.com/install.sh | sh — then press Retry.")`.

  Waiting polls `reachable()` every second until `wait_s`, honouring `ctx.cancel`. A timeout raises `StepError("Ollama didn't start. Open it from the Start menu, then press Retry.")`.

- [ ] **Step 1: Write the failing tests.** Use fakes for `reachable`, `download`, `start` and `ctx.run`:
  - `test_running_ollama_is_left_alone`: nothing is downloaded or started.
  - `test_installed_but_stopped_ollama_is_started_not_reinstalled`: `find_ollama` returns a path, `reachable` becomes True after two polls, and `download` is never called.
  - `test_missing_ollama_on_windows_is_downloaded_and_installed_silently`: `download` is called once with `OLLAMA_WINDOWS_URL`, then `ctx.run` is called with `SILENT_ARGS`.
  - `test_missing_ollama_on_linux_asks_the_user_to_install_it`: a `StepError` whose text contains the install command; no download happens.
  - `test_ollama_that_never_answers_times_out` (with `wait_s=0.1`): `StepError` mentioning "Retry".
- [ ] **Step 2: Run them and confirm they fail.** Run `uv run --group installer pytest tests/installer/test_ollama_setup.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** `_download(url, dest, on_progress, cancel)` uses `urllib.request` with 1 MiB chunks. `_start_detached` uses Windows `DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP`, and on Linux `start_new_session=True`, with output going to `DEVNULL`.
- [ ] **Step 4: Run the tests.** Same command; expected: all pass.
- [ ] **Step 5: Commit.** Message: "Make sure Ollama is installed and running during setup".

---

### Task 6: Launchers, shortcuts, registration and uninstall (`installer/desktop.py`)

**Files:**
- Create: `installer/desktop.py`, `installer/assets/memex.ico` (generated once from `images/brain.png` with Pillow at 16/32/48/256 px and committed; `installer/assets/memex.png` is a copy of the PNG for Linux), `tests/installer/test_desktop.py`

**Interfaces:**
- Produces:

```python
def launcher_text(system: str, app_dir: Path, data_dir: Path) -> str
    # Windows launch.cmd: @echo off / set "MEMEX_HOME=…" / set "HF_HOME=<app>\models" / cd /d "<app>" / ".venv\Scripts\python.exe" main.py
    # Linux launch.sh:   #!/bin/sh / export MEMEX_HOME='…' HF_HOME='…' / cd '<app>' / exec ./.venv/bin/python main.py
def write_launcher(system: str, app_dir: Path, data_dir: Path) -> Path   # <app>/launch.cmd or launch.sh (chmod 755)
def uninstall_command(app_dir: Path) -> list[str]
    # frozen: [sys.executable, "--uninstall", "--app-dir", str(app_dir)];
    # from source: [sys.executable, "-m", "installer", "--uninstall", "--app-dir", str(app_dir)]
def create_shortcuts(system: str, app_dir: Path, launcher: Path, *, desktop: bool, menu: bool) -> list[Path]
    # Windows: .lnk files via powershell WScript.Shell (Desktop from [Environment]::GetFolderPath('Desktop'),
    #          Start menu = %APPDATA%\Microsoft\Windows\Start Menu\Programs\Memex.lnk), icon = <app>\installer-assets\memex.ico
    # Linux: ~/.local/share/applications/memex.desktop (+ a copy on `xdg-user-dir DESKTOP`, falling back to ~/Desktop)
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Memex"
def register_windows(app_dir: Path, version: str, *, key: str = UNINSTALL_KEY) -> None
    # HKCU: DisplayName "Memex", DisplayVersion, InstallLocation, DisplayIcon, UninstallString (quoted command),
    #       NoModify=1, NoRepair=1, EstimatedSize (KB)
def unregister_windows(*, key: str = UNINSTALL_KEY) -> None
def uninstall(app_dir: Path, *, keep_data: bool, system: str, key: str = UNINSTALL_KEY) -> list[str]
    # Reads install.json for data_dir; removes shortcuts, registration and app_dir;
    # removes data_dir only if keep_data is False. Returns the human-readable list of what it removed.
```

- The `shortcuts` step (Task 4) copies `installer/assets/*` into `<app>/installer-assets/`, because the payload excludes `installer/`.

- [ ] **Step 1: Write the failing tests:**
  - `test_launchers_quote_paths_with_spaces`: for both systems, with app `.../Zoë Smith/Memex App` and data `.../My Data`, the text contains each path inside quotes exactly once, and the Linux text escapes a `'` in the path (`'\''`).
  - `test_windows_launcher_starts_memex` (Windows only, `skipif`): write the launcher for a fake app whose `.venv\Scripts\python.exe` is a copy of `sys.executable` and whose `main.py` writes `os.environ["MEMEX_HOME"]` to a file. Run `cmd /c launch.cmd`; the file contains the data path.
  - `test_registration_round_trip` (Windows only): `register_windows(..., key=r"Software\MemexTest\Uninstall\Memex")`, read the values back with `winreg`, then `unregister_windows(key=…)` removes the key. Clean up in a `finally` block.
  - `test_uninstall_keeps_data_by_default`: set up `app_dir` + `data_dir` + `install.json` in `tmp_path`, run `uninstall(..., keep_data=True)`. `app_dir` is gone, `data_dir` remains, and the returned list names the app folder.
  - `test_uninstall_can_remove_data`: the same with `keep_data=False`; both are gone.
  - `test_linux_desktop_entry`: `create_shortcuts("Linux", …)` with `HOME` pointing at `tmp_path` writes `memex.desktop` with `Exec="<launcher>"` and `Icon=` pointing at the PNG.
- [ ] **Step 2: Run them and confirm they fail.** Run `uv run --group installer pytest tests/installer/test_desktop.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** For PowerShell, pass the paths as `-ArgumentList`-style parameters (`param($lnk,$target,$icon)` via `-Command & {…} 'a' 'b'`) rather than interpolating them, so quotes and non-ASCII characters in paths can't break the script.
- [ ] **Step 4: Run the tests.** Same command; expected: all pass.
- [ ] **Step 5: Commit.** Message: "Add launchers, shortcuts, Windows registration and uninstall".

---

### Task 7: The Memex theme for Qt (`installer/ui/theme.py`)

**Files:**
- Create: `installer/ui/__init__.py`, `installer/ui/theme.py`, `tests/installer/test_theme.py`

**Interfaces:**
- Produces:
  - `TOKENS: dict[str, str]`, a copy of the `ui/styles.py` `:root` colours the wizard uses: `bg`, `panel`, `card`, `track`, `border`, `border-strong`, `heading`, `text`, `text-dim`, `text-muted`, `text-faint`, `accent-1`, `accent-3`, `accent-4`, `accent-tint`, `accent-edge`, `on-accent`, `ok-bg`, `ok-fg`, `ok-edge`, `busy-bg`, `busy-fg`, `busy-edge`, `err-bg`, `err-fg` and `err-edge`.
  - `stylesheet() -> str`: QSS built from `TOKENS`, giving each widget an `objectName`:
    - `#rail` with `#step`, `#step[state="on"]` and `#step[state="done"]`;
    - `QPushButton` and `QPushButton#primary`;
    - `QProgressBar` (chunk `accent-4`, trough `track`);
    - `#pill[status="ok|warn|block"]`;
    - `#card` / `#card[selected="true"]`;
    - `QLineEdit` and `QCheckBox::indicator:checked` (`accent-3`).
  - `class GradientTitle(QLabel)`: `paintEvent` draws the text with a `QLinearGradient` (`accent-1` → `accent-3` → `accent-4`), at 18 px bold.
  - `load_fonts() -> tuple[str, str]`: tries `QFontDatabase.addApplicationFont` on the payload's `ui/static/fonts/*.woff2` (path given by the caller), and returns the family names actually loaded, falling back to `("Segoe UI", "Consolas")` on Windows and `("Sans Serif", "Monospace")` elsewhere.
- [ ] **Step 1: Write the failing tests:**
  - `test_tokens_match_the_app`: parse `ui/styles.py`'s `:root { … }` block for `--name: #hex;` pairs and assert every key in `TOKENS` equals the app's value.
  - `test_stylesheet_uses_only_tokens` (Qt-free): every `#xxxxxx` in `stylesheet()` is one of `TOKENS.values()`.
  - `test_gradient_title_paints` (`importorskip` PySide6 + `qtbot`): rendering a `GradientTitle("Welcome to Memex")` into a `QImage` gives at least two distinct non-background colours.
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement** as specified.
- [ ] **Step 4: Run the tests and confirm they pass.**
- [ ] **Step 5: Commit.** Message: "Bring the Memex theme to the installer".

---

### Task 8: Screen order and what blocks *Next* (`installer/wizard.py`)

**Files:**
- Create: `installer/wizard.py`, `tests/installer/test_wizard.py`

**Interfaces:**
- Consumes: `system_check.Check`, `blocked`, `allowed_tiers` and `choose_tier`; Task 2's choices.
- Produces:

```python
PAGES = ("welcome", "check", "setup", "location", "folders", "install", "finish")
RAIL_LABELS = ("Welcome", "System check", "Setup", "Location", "Folders", "Install", "Finish")

@dataclass
class WizardState:
    system: str
    checks: list[Check] = field(default_factory=list)
    gpu_memory_mb: int = 0
    tier: Tier | None = None
    app_dir: Path | None = None
    data_dir: Path | None = None
    free_gb: dict[Path, float] = field(default_factory=dict)   # filled by the location page
    folders: list[str] = field(default_factory=list)
    upgrade: InstallRecord | None = None

def page_blocks(page: str, state: WizardState) -> str | None
    # None = Next allowed; else the reason shown under the buttons:
    #   check:    any blocking check; on Linux also an Ollama warning (it can't be installed for them)
    #   setup:    no tier chosen, or the chosen tier isn't in allowed_tiers(gpu)
    #   location: app_dir or data_dir empty; data_dir inside app_dir; app_dir inside data_dir;
    #             any drive with free_gb < need from space_by_drive
    #   folders:  no folder chosen
def next_label(page: str) -> str   # "Next", "Install" on folders, "Finish" on finish
def to_choices(state: WizardState, *, desktop: bool, menu: bool, launch: bool) -> InstallChoices
```

- [ ] **Step 1: Write the failing tests.** One per blocking rule (a parametrized table), plus:
  - `test_linux_needs_ollama_running_before_next`
  - `test_windows_lets_setup_install_ollama`
  - `test_data_folder_inside_the_app_folder_is_refused`. This one covers Part 1's deferred minor: watched or data folders inside the app folder.
  - `test_folders_page_label_is_install`
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement** as specified.
- [ ] **Step 4: Run the tests and confirm they pass.**
- [ ] **Step 5: Commit.** Message: "Add the wizard's screen order and blocking rules".

---

### Task 9: The window and screens 1–5 (`installer/ui/window.py`, `installer/ui/pages.py`)

**Files:**
- Create: `installer/ui/window.py`, `installer/ui/pages.py`, `tests/installer/test_pages.py`

**Interfaces:**
- Consumes: Tasks 2, 7 and 8, and `system_check.run_checks`, `detect_gpus` and `best_gpu`.
- Produces:
  - `class SetupWindow(QWidget)`, constructed as `__init__(self, state: WizardState, *, run_checks=..., start_install=...)`. It has a title-bar-less body, built from:
    - a left `#rail`: the logo plus `RAIL_LABELS`;
    - a `QStackedWidget` of pages;
    - a footer with *Back* / *Next* (`#primary`) / *Cancel*, plus a reason label fed from `page_blocks`.

    Methods: `go_next()`, `go_back()`, `current_page() -> str`.
  - Pages in `pages.py`, each a `QWidget` subclass with `enter(state)` and `apply(state)`:
    - **`WelcomePage`:** The README tagline, plus the requirements list from the mockup.
    - **`CheckPage`:**
      - Runs `run_checks` on a `QThread`, showing a spinner text meanwhile.
      - Shows one row per check: label, value and a `#pill` (OK / Will install / the fix text when blocking).
      - Has a *Check again* button.
    - **`SetupPage`:**
      - Shows three `#card` radio cards (label, `llm`, "needs N GB", download size from `SIZES_GB`).
      - Cards for tiers that aren't allowed are disabled.
      - The recommended tier is pre-selected and badged "RECOMMENDED".
      - A footnote gives the search models' size.
    - **`LocationPage`:**
      - Two `QLineEdit` + *Browse…* (`QFileDialog.getExistingDirectory`) pairs.
      - Shows space needed vs. free per drive, refreshed when either path changes.
      - Has a read-only line for Ollama's models folder.
    - **`FoldersPage`:**
      - Checkboxes from `default_folders`.
      - An *Add folder…* button that adds a ticked row.
      - An *Everything in my profile* checkbox, which disables the others when ticked.
      - A note: "Memex reads only the folders ticked here. You can change this later."
  - On an upgrade (`state.upgrade` set), the location page is pre-filled from the record and shows "Updating the existing install — your index and settings are kept."

- [ ] **Step 1: Write the failing tests.** All use `qtbot` and fakes for `run_checks`:
  - `test_rail_marks_done_and_current_steps`: after `go_next()` twice, the rail's `state` properties are done, done, on, and then empty.
  - `test_blocked_check_disables_next_and_shows_the_fix`: a fake check returns a `block` with fix text; *Next* is disabled and the fix text is visible.
  - `test_setup_preselects_the_recommended_tier_and_disables_too_big_ones`: with 12282 MiB, the mid card is selected and the high card is disabled.
  - `test_location_shows_space_and_blocks_when_short`: patch the free space to 5 GB; *Next* is disabled and the reason mentions space.
  - `test_folders_default_ticks_and_everything_option`: Documents and Desktop are ticked; ticking Everything gives `state.folders == ["~"]`.
  - `test_next_on_folders_reads_install`
- [ ] **Step 2: Run them and confirm they fail.** Run `uv run --group installer pytest tests/installer/test_pages.py -q`.
- [ ] **Step 3: Implement.** Follow the mockup: a 132 px rail, a body with 18–20 px padding, the title as a `GradientTitle`, and the subtitle in `text-muted`.
- [ ] **Step 4: Run the tests, then look at it.** Run the tests (expected: pass). Then run `uv run --group installer python -c "from installer.ui.window import demo; demo()"` (a `demo()` helper that opens the window with fake checks), take a screenshot with `QWidget.grab().save(...)`, and compare it against the mockup side by side.
- [ ] **Step 5: Commit.** Message: "Add the setup window and screens 1-5".

---

### Task 10: Installing and Finish screens, with the worker thread (`installer/ui/progress.py`)

**Files:**
- Create: `installer/ui/progress.py`, `tests/installer/test_progress_page.py`
- Modify: `installer/ui/window.py` (wire pages 6–7)

**Interfaces:**
- Consumes: Task 4 (`run_install`, `Context`, `BAR_STEPS`, `STEP_LABELS`, `InstallResult`).
- Produces:
  - `class InstallWorker(QObject)`: signals `started(str)`, `progress(str, int, int)`, `detail(str, str)`, `finished_step(str)` and `done(object)` (an `InstallResult`). It implements `Reporter` by emitting those signals, and runs `run_install` on a `QThread`.
  - `class InstallPage`:
    - One `QProgressBar` per `BAR_STEPS` (indeterminate while `total == 0`; "Done" / "Waiting" / "5.8 / 9.3 GB" labels).
    - An overall line ("8.1 of 17.8 GB · 48 MB/s · about 3 min left", with speed as a 10 s moving average).
    - The current detail text.
    - Buttons *Pause*/*Resume* and *Cancel* (*Cancel* asks to confirm). On failure, the message plus *Retry* (resumes from `result.step`) and *Show log*.
  - `class FinishPage`: three checkboxes (desktop shortcut, Start menu or applications menu, launch now), the answer-model line and *Finish*. *Finish* starts the launcher detached if "launch now" is ticked, then closes.
  - Closing the window during an install asks to confirm, then cancels (with rollback).
  - Every reporter call is also appended to `<data>/install.log`, created by the worker.

- [ ] **Step 1: Write the failing tests.** Use `qtbot` and a fake `run_install` that emits a scripted sequence:
  - `test_bars_follow_the_reporter`: after scripted progress for `llm` (5 of 10), that bar reads 50 and its label reads "5 / 10" (bytes formatted).
  - `test_failure_offers_retry_from_the_failed_step`: the fake returns `failed` at `embedder`. *Retry* is visible, and clicking it calls the fake with `start_at="embedder"`.
  - `test_pause_then_resume`: *Pause* sets the events, and the fake returns `paused` at `llm`. The button reads *Resume*, and clicking it resumes at `llm`.
  - `test_cancel_asks_first`: patch `QMessageBox.question` to return No; nothing is cancelled.
  - `test_done_moves_to_finish`
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement** as specified.
- [ ] **Step 4: Run the tests and confirm they pass.**
- [ ] **Step 5: Commit.** Message: "Add the installing and finish screens".

---

### Task 11: Entry point and the uninstaller window (`installer/__main__.py`)

**Files:**
- Create: `installer/__main__.py`, `installer/ui/uninstall.py`, `tests/installer/test_main.py`

**Interfaces:**
- Produces:
  - `main(argv: list[str] | None = None) -> int`:
    - `python -m installer [--payload ZIP] [--uv PATH]` opens the setup window.
    - `python -m installer --uninstall --app-dir DIR` opens the uninstall window.
    - The payload defaults to `installer/build/memex-src.zip`, built on the fly with `build_payload` if it's missing.
    - `--uv` defaults to `shutil.which("uv")`. If uv can't be found, a message box says how to get it; Part 3's frozen build bundles uv, so this only affects running from source.
    - `system = platform.system()`. Upgrade detection: `read_record(default app dir)`, plus, on Windows, `InstallLocation` from the uninstall key.
  - `UninstallWindow`:
    - It lists what will be removed.
    - A checkbox *Keep your index and settings* (ticked by default) sits next to a note: Ollama and its models stay, and how to remove them.
    - Clicking *Uninstall* calls `desktop.uninstall(...)`, then shows the list it returns.
- [ ] **Step 1: Write the failing tests:**
  - `test_uninstall_flag_opens_the_uninstaller` (patch both window classes)
  - `test_missing_payload_is_built`
  - `test_existing_install_is_detected_as_an_upgrade`: `install.json` sits in a fake default app folder.
  - `test_uninstall_window_keeps_data_unless_unticked` (`qtbot`)
- [ ] **Step 2: Run them and confirm they fail.**
- [ ] **Step 3: Implement** as specified.
- [ ] **Step 4: Run the tests, then the whole installer suite.** Run the new tests (expected: pass), then `uv run --group installer pytest tests/installer -q` and `uv run pytest -q`; both should be all green.
- [ ] **Step 5: Commit.** Message: "Add the installer entry point and uninstaller".

---

### Task 12: A real install on this machine

No new code unless something breaks; any fix follows TDD and is logged in the ledger.

- [ ] **Step 1: Install into temporary folders.** Run `uv run --group installer python -m installer`. Click through every screen:
  - App folder: `%TEMP%\memex-e2e\app with space`
  - Data folder: `%TEMP%\memex-e2e\data`
  - Folders: one small folder of notes
  - Tier: the recommended one

  Expected:
  - Every bar finishes.
  - `uv sync` builds `<app>\.venv` with `python\` inside the app folder.
  - The models land in `<app>\models`.
  - `<data>\.env`, `settings.yaml` and `install.log` exist.
  - A Start-menu shortcut and an *Installed apps* entry named Memex appear.
- [ ] **Step 2: Launch it.** Launch from the Finish screen. Memex opens in the browser, indexes the notes folder, and answers one question about it.
- [ ] **Step 3: Re-run the installer over it.** Expected: it opens as an upgrade with the folders pre-filled. Then cancel during the model step and check that Memex still launches.
- [ ] **Step 4: Uninstall from *Installed apps*.** Keep the data ticked. Expected: the app folder, shortcut and registration are gone, the data folder remains, and Ollama is untouched.
- [ ] **Step 5: Record the results and commit any fixes.** Note in the ledger anything that only Part 3's clean machines can confirm (the Ollama silent install, a fresh Windows without uv's cache).
