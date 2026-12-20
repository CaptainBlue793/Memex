# Installer Part 1 — App Readiness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Memex installable by someone other than its author: a separate data folder, settings the installer can write, an embedder guard, a uv lockfile instead of conda, and `memex doctor`.

**Architecture:** One new stdlib-only path module (`utils/paths.py`) decides where data, `.env` and `settings.yaml` live, driven by the `MEMEX_HOME` env var; with it unset, every path is exactly what it is today. One new stdlib-only detection module (`utils/system_check.py`) does the hardware checks and tier choice; `main.py --doctor` prints it, and Part 2 (the Qt installer) bundles the same file. Packaging moves to `pyproject.toml` + `uv.lock`.

**Tech Stack:** Python 3.12, PyYAML, python-dotenv, ChromaDB, pytest/pytest-mock, uv.

**Spec:** `docs/superpowers/specs/2026-12-20-installer-design.md` (section "Changes to Memex itself").

**Series:** Part 1 of 3. Part 2 = the Qt wizard (`installer/`), Part 3 = release builds and clean-machine tests. Each gets its own plan once the previous part lands.

## Global Constraints

- `MEMEX_HOME` unset ⇒ behaviour identical to today (project-root `data/`, project-root `.env`, `config.yaml` only). The existing 618 tests must pass with it unset.
- `utils/paths.py` and `utils/system_check.py` import only the Python standard library (plus `yaml` in `paths.py`, which is a Memex dependency anyway). `system_check.py` must run on a bare Python 3.12 with nothing installed.
- The installer never writes `config.yaml`; machine/user values go in `<MEMEX_HOME>/.env` and `<MEMEX_HOME>/settings.yaml`.
- Tiers (by GPU memory): ≥ 16 GB → `qwen3:14b`, `num_ctx` 12288; 12–15 GB → `qwen3:8b`, 8192; 8–11 GB → `qwen3:4b`, 4096; < 8 GB → blocked. Search models everywhere: `BAAI/bge-m3`, `BAAI/bge-reranker-v2-m3`.
- Requirement checks: NVIDIA GPU (block), GPU memory ≥ 8 GB (block), driver ≥ `MIN_DRIVER` (block), RAM ≥ 16 GB (warn), free disk ≥ 20 GB (block), Windows 10/11 or Linux x86_64 (block otherwise; non-Ubuntu Linux = warn), Ollama reachable (warn — the installer fixes it).
- Test command until Task 7: `"$USERPROFILE/anaconda3/envs/starGPU/python.exe" -m pytest` (written `$PY -m pytest` below). From Task 7 on: `uv run pytest`.
- Commits end with the session's `Co-Authored-By` / `Claude-Session` lines.

## Review Focus

1. **A "16 GB" card reports less than 16 GB.** The RTX 5070 Ti here reports 16303 MiB, not 16384. It must land in the 16 GB tier, and 12 GB / 8 GB cards (≈12282 / ≈8188 MiB) in theirs. → Task 5 `test_tier_tolerates_reported_memory`.
2. **`nvidia-smi` missing, hanging or failing.** Expect a "No NVIDIA GPU found" block with a fix hint, not a crash or a hang. → Task 5 `test_detect_gpus_handles_missing_or_failing_tool`.
3. **An existing install with an index but no embedder record.** Upgrading must not wipe the index when the model and vector size still match. → Task 4 `test_legacy_store_is_adopted_not_reset`.
4. **A broken or empty `settings.yaml`.** Fall back to `config.yaml`'s folders with a warning, never "index nothing" or crash. → Task 2 `test_bad_settings_file_falls_back`.
5. **`MEMEX_HOME` with spaces, or a folder that doesn't exist yet.** Paths must resolve, and the folders get created on first use. → Task 1 `test_memex_home_with_spaces_is_created`.

---

### Task 1: The data folder (`MEMEX_HOME`)

**Files:**
- Create: `utils/paths.py`
- Modify: `storage/manifest.py:53-56` (`_default_db_path`), `storage/vector_store.py:59-62`, `utils/logger.py:16,39`, `main.py:25,171,194-213`, `ui/model_setup.py:256`
- Test: `tests/test_paths.py`

**Interfaces:**
- Produces (in `utils/paths.py`):
  - `PROJECT_ROOT: Path`, the repo/app root (`Path(__file__).resolve().parents[1]`)
  - `memex_home() -> Path | None`: `Path(os.environ["MEMEX_HOME"]).expanduser()` if the variable is set and non-empty, else `None`. Read on every call, never cached, so tests can `monkeypatch.setenv`.
  - `data_path(configured: str | Path) -> Path`: absolute → unchanged. `memex_home()` is None → `Path(configured)` unchanged (today's cwd-relative behaviour). Otherwise a leading `data` part is replaced by `memex_home()`, and any other relative path is joined under it. So `data/chroma` → `<HOME>/chroma`, `data/manifest.db` → `<HOME>/manifest.db`.
  - `env_file() -> Path`: `<HOME>/.env` if set, else `PROJECT_ROOT / ".env"`
  - `load_env() -> None`: `load_dotenv(env_file())` (real environment variables keep precedence)

- [ ] **Step 1: Write the failing tests** in `tests/test_paths.py`:

```python
def test_unset_home_keeps_todays_paths(monkeypatch):
    monkeypatch.delenv("MEMEX_HOME", raising=False)
    assert paths.data_path("data/chroma") == Path("data/chroma")
    assert paths.env_file() == paths.PROJECT_ROOT / ".env"

def test_home_replaces_the_data_prefix(monkeypatch, tmp_path):
    monkeypatch.setenv("MEMEX_HOME", str(tmp_path))
    assert paths.data_path("data/chroma") == tmp_path / "chroma"
    assert paths.data_path("data/manifest.db") == tmp_path / "manifest.db"
    assert paths.data_path("logs/x.log") == tmp_path / "logs" / "x.log"
    assert paths.env_file() == tmp_path / ".env"

def test_absolute_paths_are_left_alone(monkeypatch, tmp_path):
    monkeypatch.setenv("MEMEX_HOME", str(tmp_path))
    p = tmp_path.parent / "elsewhere.db"
    assert paths.data_path(p) == p

def test_memex_home_with_spaces_is_created(monkeypatch, tmp_path):
    home = tmp_path / "My Memex Data"          # does not exist yet
    monkeypatch.setenv("MEMEX_HOME", str(home))
    store = VectorStore()                       # storage.vector_store
    assert store.chroma_dir == home / "chroma" and store.chroma_dir.is_dir()
    assert Manifest().db_path.parent == home    # storage.manifest

def test_model_choice_is_saved_to_the_home_env(monkeypatch, tmp_path):
    monkeypatch.setenv("MEMEX_HOME", str(tmp_path))
    model_setup.save_model_config("qwen3:8b", "BAAI/bge-m3")
    text = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "OLLAMA_MODEL=qwen3:8b" in text and "EMBED_MODEL=BAAI/bge-m3" in text
```

- [ ] **Step 2: Run them and confirm they fail.** Run: `$PY -m pytest tests/test_paths.py -v`. Expected: FAIL, `ModuleNotFoundError: utils.paths`.

- [ ] **Step 3: Implement `utils/paths.py`** as in Interfaces. Then route every caller through it:
  - `manifest._default_db_path` returns `data_path(cfg.get("manifest_db", "data/manifest.db"))`, and makes sure the parent folder exists (`Manifest()` must work on an empty `MEMEX_HOME`).
  - `VectorStore.__init__`'s default branch uses `data_path(cfg.get("chroma_dir", "data/chroma"))`.
  - `logger` uses `log_file = data_path(cfg.get("log_file", "data/memex.log"))`.
  - `main.check_data_dirs` builds its three folders with `data_path(...)` instead of `project_root / ...`.
  - `main.py:171` and `ui/model_setup.py:256` use `env_file()`.
  - `load_dotenv()` in `main.py:25` and `utils/logger.py:16` becomes `load_env()`.

  `ChatStore` needs no change: `ui/app.py:114` puts it next to the manifest.

- [ ] **Step 4: Run the new tests and the full suite.** Run `$PY -m pytest tests/test_paths.py -v` (expected: 5 passed), then `$PY -m pytest -q` (expected: everything passes, no new failures).

- [ ] **Step 5: Commit.** `git add utils/paths.py tests/test_paths.py storage/ utils/logger.py main.py ui/model_setup.py && git commit` with the message "Keep data and settings in MEMEX_HOME when it is set".

---

### Task 2: Folders to read from `settings.yaml`, and never index the data folder

**Files:**
- Modify: `utils/paths.py`, `ingestion/watcher.py:37-42` (`_load_config`), `ingestion/watcher.py:97-100` (`get_exclusions`)
- Test: `tests/test_paths.py`, `tests/test_watcher.py`

**Interfaces:**
- Consumes: `memex_home()` (Task 1)
- Produces:
  - `settings_file() -> Path | None`: `<HOME>/settings.yaml`, or `None` when `MEMEX_HOME` is unset
  - `load_user_settings() -> dict`: the parsed file. Returns `{}` when there's no file, and also when the file is unreadable, isn't valid YAML or isn't a mapping; those three cases log a warning.
  - `watcher._load_config()`: `config.yaml`, with `watch.directories` replaced by the user's list when `load_user_settings()` has a non-empty `watch.directories` list. v1 overlays only that key; other keys in `settings.yaml` are ignored.

- [ ] **Step 1: Write the failing tests:**

```python
# tests/test_watcher.py
def test_settings_folders_replace_config_folders(monkeypatch, tmp_path):
    monkeypatch.setenv("MEMEX_HOME", str(tmp_path))
    (tmp_path / "settings.yaml").write_text(
        'watch:\n  directories:\n    - "~/Documents"\n', encoding="utf-8")
    cfg = watcher._load_config()
    assert cfg["watch"]["directories"] == ["~/Documents"]
    assert cfg["watch"]["exclude_dirs"]          # the rest of config.yaml survives

@pytest.mark.parametrize("body", ["watch: [unclosed", "just a string",
                                  "watch:\n  directories: []\n"])
def test_bad_settings_file_falls_back(monkeypatch, tmp_path, body):
    monkeypatch.setenv("MEMEX_HOME", str(tmp_path))
    (tmp_path / "settings.yaml").write_text(body, encoding="utf-8")
    assert watcher._load_config()["watch"]["directories"] == ["~"]   # config.yaml's value

def test_data_folder_is_never_indexed(monkeypatch, tmp_path):
    monkeypatch.setenv("MEMEX_HOME", str(tmp_path))
    globs, _ = watcher.get_exclusions(watcher._load_config())
    assert f"{watcher.expand_path(str(tmp_path))}/**" in globs
```

- [ ] **Step 2: Run them and confirm they fail.** Run: `$PY -m pytest tests/test_watcher.py -k "settings or data_folder" -v`. Expected: FAIL (the settings file is ignored, and the data folder isn't in the exclusions).

- [ ] **Step 3: Implement** `settings_file`, `load_user_settings` and the overlay in `watcher._load_config`. In `get_exclusions`, also append `f"{expand_path(str(home))}/**"` when `memex_home()` is set. That covers Linux's `~/.local/share/memex/data`, which `exclude_dirs` doesn't catch the way it catches Windows' `AppData`.

- [ ] **Step 4: Run the watcher tests and the full suite.** Run `$PY -m pytest tests/test_watcher.py tests/test_paths.py -v` (expected: pass), then `$PY -m pytest -q`.

- [ ] **Step 5: Commit** with the message "Read the folders to index from MEMEX_HOME/settings.yaml".

---

### Task 3: Context size from `.env` (`OLLAMA_NUM_CTX`)

**Files:**
- Modify: `agents/summarizer.py:178`
- Test: `tests/test_ollama_llm.py` (it already covers the summarizer's Ollama options)

**Interfaces:**
- Produces: `num_ctx = int(os.getenv("OLLAMA_NUM_CTX") or cfg.get("num_ctx", 12288))`. A value that isn't a number logs a warning and falls back to the config value.

- [ ] **Step 1: Write the failing tests.** Two of them. `test_num_ctx_env_overrides_config`: with `OLLAMA_NUM_CTX=4096`, the `options` passed to `OllamaLLM` have `num_ctx == 4096`. `test_bad_num_ctx_env_falls_back`: with `OLLAMA_NUM_CTX=lots`, `num_ctx == 12288`. Patch `agents.ollama_llm.OllamaLLM` the way the existing tests in that file do.
- [ ] **Step 2: Run them and confirm they fail.** Run `$PY -m pytest tests/test_ollama_llm.py -k num_ctx -v`. Expected: the first test fails (12288 != 4096).
- [ ] **Step 3: Implement** the override in `_init_ollama`.
- [ ] **Step 4: Run them and confirm they pass.** Same command; expected: 2 passed.
- [ ] **Step 5: Commit** with the message "Let OLLAMA_NUM_CTX set the answer model's context size".

---

### Task 4: Record which embedder built the index

The app already rebuilds the index when the vector **size** changes (`ui/app.py:142-146`, `VectorStore.ensure_dimension`). Two different 1024-dimension models would still mix their vectors silently. This task records the model's **name** too, and rebuilds the same way when the name changes. It reuses the existing automatic flow; the spec described a stop-and-ask screen instead (see the handoff note).

**Files:**
- Modify: `storage/vector_store.py` (add two methods; `ensure_dimension` stays for existing callers), `ui/app.py:142-146`
- Test: `tests/test_vector_store.py`, `tests/test_background_index.py` or `tests/test_startup.py` (whichever already drives `_start_indexer`; the plan's author didn't check which)

**Interfaces:**
- Produces (on `VectorStore`):
  - `embedder_changed(model: str, dim: int) -> bool`. Reads `<chroma_dir>/embedder.json` (`{"model": str, "dim": int}`). Returns False when the store is empty. When there's no file (a legacy store), it compares only `current_dimension()` to `dim`. When there is a file, it returns True if the model or the dim differs.
  - `ensure_embedder(model: str, dim: int) -> bool`. If `embedder_changed`, it calls `reset()` and returns True. In every case it then writes `embedder.json`.
  - The sidecar file is used because Chroma refuses metadata changes to an existing collection that touch `hnsw:space`.
- `ui/app.py`: `if vector_store.embedder_changed(embedder.model_name, embedder.embedding_dim): manifest.forget_vectors()`, then `vector_store.ensure_embedder(...)`. Keep the existing order: forget, then reset.

- [ ] **Step 1: Write the failing tests** in `tests/test_vector_store.py`, using a temporary `chroma_dir` and 4-dimension vectors:

```python
def test_legacy_store_is_adopted_not_reset(store):          # has vectors, no embedder.json
    store.upsert(ids=["a"], embeddings=[[.1,.2,.3,.4]], documents=["x"], metadatas=[{"p": "x"}])
    assert store.ensure_embedder("BAAI/bge-m3", 4) is False
    assert store.count() == 1
    assert json.loads((store.chroma_dir / "embedder.json").read_text()) == {"model": "BAAI/bge-m3", "dim": 4}

def test_same_size_different_model_resets(store):
    store.upsert(...)                                   # as above
    store.ensure_embedder("BAAI/bge-m3", 4)
    assert store.embedder_changed("other/model-4d", 4) is True
    assert store.ensure_embedder("other/model-4d", 4) is True and store.count() == 0

def test_empty_store_never_counts_as_changed(store):
    assert store.embedder_changed("anything", 4) is False
```

  Add a startup-level test as well: when `embedder_changed` is True, `manifest.forget_vectors` is called before the reset.

- [ ] **Step 2: Run them and confirm they fail.** Run `$PY -m pytest tests/test_vector_store.py -k embedder -v`. Expected: FAIL with `AttributeError: ... ensure_embedder`.
- [ ] **Step 3: Implement** the two methods and the `ui/app.py` change.
- [ ] **Step 4: Run the tests and the full suite.** Run `$PY -m pytest tests/test_vector_store.py tests/test_startup.py tests/test_background_index.py -v`, then `$PY -m pytest -q`.
- [ ] **Step 5: Commit** with the message "Rebuild the index when the embedding model changes, not only its size".

---

### Task 5: Hardware check and tier choice (`utils/system_check.py`)

**Files:**
- Create: `utils/system_check.py` (standard library only; no `utils.*` imports, so Part 2 can bundle the file alone)
- Test: `tests/test_system_check.py`

**Interfaces:**
- Produces:

```python
@dataclass(frozen=True)
class Gpu:   name: str; memory_mb: int; driver: str            # driver e.g. "621.47"

@dataclass(frozen=True)
class Tier:  key: str; llm: str; num_ctx: int; min_memory_mb: int; label: str

@dataclass(frozen=True)
class Check: key: str; label: str; value: str; status: str; fix: str = ""
             # status ∈ {"ok", "warn", "block"}; key ∈ {"gpu","gpu_memory","driver","ram","disk","os","ollama"}

TIERS: tuple[Tier, ...] = (
    Tier("high", "qwen3:14b", 12288, 15_000, "Best answers"),
    Tier("mid",  "qwen3:8b",   8192, 11_000, "Balanced"),
    Tier("low",  "qwen3:4b",   4096,  7_500, "Fastest"),
)  # thresholds sit below the nominal 16/12/8 GB because cards report less (16 GB → 16303 MiB)
EMBED_MODEL = "BAAI/bge-m3";  RERANKER_MODEL = "BAAI/bge-reranker-v2-m3"
MIN_DRIVER: tuple[int, int]   # see Step 3
MIN_RAM_GB = 16;  MIN_DISK_GB = 20

def parse_nvidia_smi(csv_text: str) -> list[Gpu]          # output of the query below
def detect_gpus(timeout: float = 10.0) -> list[Gpu]       # [] if nvidia-smi is missing, fails, or times out
def best_gpu(gpus: list[Gpu]) -> Gpu | None               # the one with the most memory
def choose_tier(memory_mb: int) -> Tier | None            # first tier whose min_memory_mb <= memory_mb
def allowed_tiers(memory_mb: int) -> list[Tier]           # every tier the card can run
def total_ram_gb() -> float                               # Windows: GlobalMemoryStatusEx via ctypes; Linux: /proc/meminfo
def ollama_reachable(host: str = "http://localhost:11434", timeout: float = 2.0) -> bool   # GET /api/tags
def run_checks(install_dir: Path, *, gpus: list[Gpu] | None = None,
               ram_gb: float | None = None, ollama: bool | None = None) -> list[Check]
               # keyword args let tests and the installer inject values; None = detect
def blocked(checks: list[Check]) -> bool
def format_report(checks: list[Check], tier: Tier | None) -> str
```

  - The `nvidia-smi` query: `nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits`
  - Disk: `shutil.disk_usage` on the nearest existing parent of `install_dir`
  - OS:
    - Windows: `platform.system()=="Windows"` and `sys.getwindowsversion().major == 10` covers both 10 and 11 → ok.
    - Linux x86_64 with `ID=ubuntu` and `VERSION_ID` in `{"22.04", "24.04"}` in `/etc/os-release` → ok. Any other Linux x86_64 → warn, with "Tested on Ubuntu 22.04/24.04".
    - Anything else → block.

- [ ] **Step 1: Write the failing tests** in `tests/test_system_check.py`. They use fixture strings and injected values only: no real `nvidia-smi`, network or hardware.

```python
SMI = "NVIDIA GeForce RTX 5070 Ti, 16303, 621.47\n"

def test_parse_nvidia_smi():
    assert sc.parse_nvidia_smi(SMI) == [sc.Gpu("NVIDIA GeForce RTX 5070 Ti", 16303, "621.47")]

@pytest.mark.parametrize("mb,tier", [(16303, "high"), (24564, "high"), (12282, "mid"),
                                     (8188, "low"), (6144, None)])
def test_tier_tolerates_reported_memory(mb, tier):
    t = sc.choose_tier(mb);  assert (t.key if t else None) == tier

def test_two_gpus_use_the_largest():
    gpus = sc.parse_nvidia_smi("RTX 3060, 12288, 621.47\nRTX 4090, 24564, 621.47\n")
    assert sc.best_gpu(gpus).memory_mb == 24564

@pytest.mark.parametrize("effect", [FileNotFoundError, subprocess.TimeoutExpired("nvidia-smi", 10),
                                    subprocess.CalledProcessError(9, "nvidia-smi")])
def test_detect_gpus_handles_missing_or_failing_tool(mocker, effect):
    mocker.patch("subprocess.run", side_effect=effect)
    assert sc.detect_gpus() == []

def test_no_gpu_blocks_with_a_fix(tmp_path):
    checks = {c.key: c for c in sc.run_checks(tmp_path, gpus=[], ram_gb=32, ollama=True)}
    assert checks["gpu"].status == "block" and checks["gpu"].fix
    assert sc.blocked(list(checks.values()))

def test_old_driver_blocks(tmp_path):
    old = f"{sc.MIN_DRIVER[0] - 1}.00"
    checks = {c.key: c for c in sc.run_checks(tmp_path, gpus=[sc.Gpu("RTX", 16303, old)], ram_gb=32, ollama=True)}
    assert checks["driver"].status == "block"

def test_low_ram_warns_and_missing_ollama_warns(tmp_path):
    checks = {c.key: c for c in sc.run_checks(tmp_path, gpus=[sc.Gpu("RTX", 16303, "621.47")], ram_gb=8, ollama=False)}
    assert checks["ram"].status == "warn" and checks["ollama"].status == "warn"
    assert not sc.blocked(list(checks.values()))

def test_runs_without_memex_dependencies():
    # system_check must import on a bare interpreter: check it imports nothing outside the stdlib
    tree = ast.parse(Path(sc.__file__).read_text(encoding="utf-8"))
    roots = {n.split(".")[0] for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))
             for n in ([a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""])}
    assert roots <= set(sys.stdlib_module_names) | {"__future__"}
```

- [ ] **Step 2: Run them and confirm they fail.** Run `$PY -m pytest tests/test_system_check.py -v`. Expected: FAIL, `ModuleNotFoundError`.

- [ ] **Step 3: Implement `utils/system_check.py`.** Before setting `MIN_DRIVER`, look up the minimum NVIDIA driver for the CUDA 12.8 runtime that PyTorch's cu128 wheels need, separately for Linux and Windows, in NVIDIA's CUDA toolkit release notes. The spec believes it is 570.x. Use the higher of the two values, and cite the source in a comment. Driver strings compare as `(major, minor)` integer tuples. The fix text for each blocking check says what to do in one sentence (for example "Update your NVIDIA driver from nvidia.com/drivers").

- [ ] **Step 4: Run the tests.** Run `$PY -m pytest tests/test_system_check.py -v`. Expected: all pass.

- [ ] **Step 5: Smoke-test it on this machine.** Run `$PY -c "from pathlib import Path; from utils import system_check as s; c=s.run_checks(Path('.')); print(s.format_report(c, s.choose_tier(s.best_gpu(s.detect_gpus()).memory_mb)))"`. Expected: GPU RTX 5070 Ti / 16303 MiB, driver 621.47, ok; RAM ~31 GB, ok; recommended tier `qwen3:14b`.

- [ ] **Step 6: Commit** with the message "Add the hardware check and tier choice shared with the installer".

---

### Task 6: `memex doctor`

**Files:**
- Modify: `main.py` (`main()` and the `__main__` block)
- Test: `tests/test_doctor.py`

**Interfaces:**
- Consumes: `run_checks`, `blocked`, `format_report`, `choose_tier`, `best_gpu`, `detect_gpus` (Task 5); `memex_home()` and `PROJECT_ROOT` (Task 1)
- Produces: `doctor() -> int` in `main.py`. It prints `format_report(...)` for `install_dir = memex_home() or PROJECT_ROOT`, and returns 1 if `blocked(checks)` else 0. `python main.py --doctor` calls `sys.exit(doctor())` before the pre-flight checks, so it works even when Ollama is down.

- [ ] **Step 1: Write the failing tests.** `test_doctor_exit_code_follows_blocking_checks`: patch `utils.system_check.run_checks` once to return one `block` Check (expect `doctor() == 1`) and once to return only `ok` Checks (expect `0`), and check that the printed output contains each check's label. `test_doctor_flag_skips_preflight`: run `main.main(["--doctor"])` with `check_ollama` patched to raise. Expect `SystemExit` with the doctor's code, and `check_ollama` never called.
- [ ] **Step 2: Run them and confirm they fail.** Run `$PY -m pytest tests/test_doctor.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `doctor()`, and change `main()` to `main(argv: list[str] | None = None)`. Use `argparse` with a single `--doctor` flag; the `__main__` block calls `main()`.
- [ ] **Step 4: Run the tests, then the real command.** Run the tests (expected: pass), then `$PY main.py --doctor` (expected: the report from Task 5 Step 5, exit code 0).
- [ ] **Step 5: Commit** with the message "Add memex doctor (python main.py --doctor)".

---

### Task 7: uv lockfile instead of conda

**Files:**
- Create: `pyproject.toml`, `uv.lock` (generated)
- Delete: `requirements.txt`
- Modify: `memex.bat`, `README.md` (the "Getting started" → "Requirements" / install steps around lines 81–100), `.gitignore` (check that `.venv/` is still listed; it is today)

**Interfaces:**
- Produces: `uv sync --frozen` builds a working `.venv` with Python 3.12 and the cu128 torch build; `uv run pytest` and `uv run python main.py` work. Part 2's installer runs exactly `uv sync --frozen`.

- [ ] **Step 1: Write `pyproject.toml`.**
  - `[project]`: `name = "memex"`, `requires-python = ">=3.12,<3.13"`, and `dependencies` = every runtime pin from `requirements.txt` copied exactly, except `python-magic`, which nothing imports (`grep -rn "import magic"` finds nothing). Dropping it also removes the `libmagic` system package from the Linux requirements. Add `torch>=2.3`. Don't pin numpy or opencv; let the resolver choose, and Step 4 proves the result.
  - `[dependency-groups]`: `dev = ["pytest==8.2.2", "pytest-mock==3.14.0"]`.
  - `[[tool.uv.index]]`: `name = "pytorch-cu128"`, `url = "https://download.pytorch.org/whl/cu128"`, `explicit = true`.
  - `[tool.uv.sources]`: `torch = { index = "pytorch-cu128" }`.
  - `[tool.uv]`: `package = false`, because Memex runs as a project folder rather than an installed package.
- [ ] **Step 2: Lock it.** Run `uv lock`. Expected: `uv.lock` is created, and torch resolves to a stable `+cu128` version (not a `.dev` nightly).
- [ ] **Step 3: Build a fresh environment.** Run `uv sync --frozen`, then `uv run python -c "import torch; print(torch.__version__, torch.cuda.is_available())"`. Expected: a `+cu128` version and `True`.
- [ ] **Step 4: Run the full suite in it.** Run `uv run pytest -q`. Expected: everything passes, with the same count as under conda plus this plan's new tests. If OCR tests fail on a numpy/opencv mismatch, which `requirements.txt`'s OCR note warns about, pin the two versions from the working conda env (`numpy==2.5.5`, `opencv-python==5.1.0.95`) and re-lock.
- [ ] **Step 5: Update the launcher and the README.** `memex.bat` becomes: `cd /d "%~dp0"`, then `uv run --frozen python main.py`, then `pause`, with a message to install uv first if `uv` isn't found. The conda search and the Streamlit fallback go. In the README, install becomes "install uv → `uv sync` → `uv run python main.py`"; mention `python main.py --doctor`; drop the manual torch step.
- [ ] **Step 6: Commit** (`pyproject.toml uv.lock memex.bat README.md`, and `git rm requirements.txt`) with the message "Install with uv and a lockfile instead of conda".

---

## Done when

- `uv run pytest -q` passes.
- `uv run python main.py --doctor` reports this machine correctly.
- With `MEMEX_HOME=%TEMP%\memex-try` and a `settings.yaml` listing one small folder, `uv run python main.py` starts and indexes only that folder. The index, manifest, chats, log and `.env` all land under `MEMEX_HOME`, and nothing new appears in the project's `data/`.
