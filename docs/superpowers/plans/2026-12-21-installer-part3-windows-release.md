# Installer Part 3 — Windows release (`MemexSetup.exe`) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the Part 2 wizard into one downloadable `MemexSetup.exe` that installs Memex on a clean Windows PC with an NVIDIA GPU, and publish it as a GitHub release.

**Architecture:** PyInstaller **onefile**, windowed. It bundles the wizard, a pinned `uv.exe`, the Memex source zip built from a git tag, TTF fonts converted from the app's `.woff2`, and the icon. The build runs in its own uv environment, which has only the `release` dependency group, so torch and the app's libraries can never end up in the exe. At install time the exe copies itself into the app folder as `uninstall.exe`, and the *Installed apps* entry points there. When the uninstaller starts from inside the folder it is about to delete, it relaunches from a temporary copy, which deletes itself afterwards.

**Tech Stack:** Python 3.12, PySide6-Essentials 6.12.1, PyInstaller 6.x, fontTools + brotli (build only), uv 0.9.30 (bundled), Windows Sandbox (clean-machine test), `gh` (release).

**Spec:** `docs/superpowers/specs/2026-12-20-installer-design.md` — sections *Goals*, *Non-goals* (no code signing), *What "Install" does*, *Where the code lives*, *Testing*.

## Global Constraints

- **Windows only in this part.** The Linux AppImage is Part 4. Every new code path is a no-op or skipped on Linux; the existing Linux behaviour must not change.
- **Unsigned.** The README explains SmartScreen's *More info → Run anyway* (spec Non-goals).
- **No admin rights, no telemetry.** The exe has no manifest asking for elevation (`uac_admin` off) and makes no network calls except the installs the wizard already does (spec Anti-goals).
- **The exe is built from a clean tree at a tag.** The payload zip and the frozen wizard come from the same commit. The release build refuses a dirty tree, or a tag that doesn't match `installer.__version__`.
- **Pins.** uv **0.9.30** (sha256 checked at build time); PySide6-Essentials **6.12.1** (as in `uv.lock`).
- **Size guard.** The exe must be under **150 MB**, and its archive must contain no `torch`, `transformers`, `sentence_transformers`, `chromadb`, `streamlit` or `langchain*` module.
- **Existing tests stay green.** Run `uv run --group installer pytest -q` (currently 823); tests that need a frozen exe or Windows are skip-marked elsewhere.
- **Licences.** Ship `THIRD-PARTY-NOTICES.txt` inside the exe and attach it to the release: PySide6/Qt LGPLv3, uv MIT/Apache-2.0, Inter OFL, Fira Code OFL.

## Review Focus

1. **Uninstall from *Installed apps*** while `uninstall.exe` sits inside the app folder it deletes. A reasonable person expects the folder fully gone and nothing left in `%TEMP%` a minute later. Tested in Task 3 with fakes; checked for real in Tasks 6 and 7.
2. **User names with spaces or non-ASCII letters** (`C:\Users\Ana María\AppData\Local\Temp`) in the relaunch and self-delete commands. Paths are passed as list arguments, never through a shell string, except the single `cmd /c` self-delete, whose quoting a test pins down (Task 3).
3. **Running a newer `MemexSetup.exe` over an older install.** `uninstall.exe` is replaced with the new one, and a record with keys this version doesn't know still reads (Task 4: unknown keys).
4. **Bundle bloat.** A build env that has torch installed would silently produce a multi-GB exe. Guarded by the separate build env and the archive check (Task 5).
5. **Wrong-commit payload.** Building the exe from one commit with a payload from another installs code that doesn't match the wizard. Guarded by the clean-tree and tag checks (Task 5).

---

### Task 1: Find bundled files when frozen

**Files:**
- Create: `installer/bundle.py`
- Modify: `installer/__main__.py` (`find_uv`, `find_payload`), `installer/ui/window.py` and `installer/ui/uninstall.py` (default `font_dir`), `installer/steps.py` (`ASSETS`)
- Create: `installer/frozen_entry.py`
- Test: `tests/installer/test_bundle.py`, `tests/installer/test_main.py`

**Interfaces:**
- Produces: `bundle.is_frozen() -> bool`; `bundle.bundled(name: str) -> Path | None` (the path under `sys._MEIPASS` if frozen and the file or folder exists, else None); constants `BUNDLED_UV = "uv.exe"`, `BUNDLED_PAYLOAD = "memex-src.zip"`, `BUNDLED_FONTS = "fonts"`, `BUNDLED_ASSETS = "assets"`. Task 5 puts files at exactly these names.
- `frozen_entry.py` is the PyInstaller entry script. It contains only `from installer.__main__ import main` and `sys.exit(main())`, so the frozen exe never runs `__main__.py`'s path bootstrap.

- [ ] **Step 1: Write the failing tests.**
  - `test_bundled_is_none_from_source`: with `sys.frozen` unset, `bundled("uv.exe") is None`.
  - `test_bundled_finds_file_when_frozen(tmp_path, monkeypatch)`: set `sys.frozen=True` and `sys._MEIPASS=tmp_path`, create `tmp_path/"uv.exe"`, and assert `bundled("uv.exe") == tmp_path/"uv.exe"`; `bundled("missing") is None`.
  - In `test_main.py`:
    - `test_find_uv_prefers_bundled`: frozen with a bundled `uv.exe`; `find_uv(None)` returns it, even when `shutil.which` would find another.
    - `test_find_payload_uses_bundled_and_never_builds`: frozen with a bundled zip; `find_payload(None)` returns it, and `build_payload` is monkeypatched to raise.
    - `test_find_uv_explicit_flag_still_wins`: `--uv` beats the bundled copy.
- [ ] **Step 2: Run** `uv run --group installer pytest tests/installer/test_bundle.py tests/installer/test_main.py -q`. Expected: FAIL (`installer.bundle` missing).
- [ ] **Step 3: Implement `installer/bundle.py`, then route the lookups through it.** The order is: explicit flag → bundled → current behaviour. Fonts and assets default to `bundled(...) or` today's repo path.
- [ ] **Step 4: Run the same command.** Expected: PASS. Then run the installer suite: `uv run --group installer pytest tests/installer -q`. Expected: all pass.
- [ ] **Step 5: Commit** "Find uv, the payload, fonts and assets inside the frozen installer".

### Task 2: TTF fonts for the frozen wizard

**Files:**
- Create: `installer/build.py` (this task adds only `convert_fonts`; Task 5 fills in the rest)
- Modify: `pyproject.toml` / `uv.lock` (new group `release = ["pyinstaller>=6.11", "PySide6-Essentials==6.12.1", "fonttools>=4.50", "brotli>=1.1"]`)
- Test: `tests/installer/test_build.py`

**Interfaces:**
- Produces: `build.convert_fonts(src: Path, out: Path) -> list[Path]`. It writes one `.ttf` per `.woff2` in `src`, with the same stem, and copies `*-LICENSE.txt` alongside.

- [ ] **Step 1: Write the failing test.** `test_convert_fonts_makes_loadable_ttf(tmp_path, qtbot)`. It runs `pytest.importorskip("fontTools")`, then `convert_fonts(Path("ui/static/fonts"), tmp_path)`. Expected results:
  - It returns `InterVariable.ttf` and `FiraCode-Regular.ttf`.
  - The license files are copied alongside.
  - `load_fonts(tmp_path)` returns families whose names contain `"Inter"` and `"Fira Code"`. Today it falls back to Segoe UI/Consolas: that fallback is the bug.
- [ ] **Step 2: Run** `uv run --group installer --group release pytest tests/installer/test_build.py -q`. Expected: FAIL (no `convert_fonts`). This first sync adds the group to `uv.lock`.
- [ ] **Step 3: Implement** with `fontTools.ttLib.TTFont(path)`, `font.flavor = None` and `font.save(out/...)`.
- [ ] **Step 4: Run** the test command again. Expected: PASS.
- [ ] **Step 5: Commit** "Convert the app's fonts to TTF for the setup wizard" (include `pyproject.toml` and `uv.lock`).

### Task 3: The frozen uninstaller lives outside what it deletes

**Files:**
- Modify: `installer/desktop.py` (`uninstall_command`, new helpers), `installer/steps.py` (`shortcuts` step, `KEEP`), `installer/__main__.py` (relaunch and cleanup flags)
- Test: `tests/installer/test_desktop.py`, `tests/installer/test_main.py`, `tests/installer/test_runner.py` (or wherever the shortcuts step is tested)

**Interfaces:**
- Produces:
  - `desktop.UNINSTALLER = "uninstall.exe"`.
  - `desktop.copy_uninstaller(app_dir: Path, exe: Path) -> Path`: copies `exe` to `app_dir/UNINSTALLER`, replacing an older copy.
  - `desktop.uninstall_command(app_dir)`: when frozen, returns `[str(app_dir/UNINSTALLER), "--uninstall", "--app-dir", str(app_dir)]`.
  - `desktop.relaunch_outside(app_dir: Path, exe: Path, args: list[str], *, temp_dir: Path, popen=subprocess.Popen) -> bool`: if `exe` is inside `app_dir`, copies it to `temp_dir/f"memex-uninstall-{os.getpid()}.exe"`, starts it with `args + ["--cleanup-self"]` and returns True; otherwise returns False.
  - `desktop.self_delete_command(exe: Path) -> list[str]`: `["cmd", "/c", <script>]`. The script waits up to about 30 s for the file to unlock (retry `del` with `ping -n 2 127.0.0.1 >nul` between tries), then exits. It is started detached with `CREATE_NO_WINDOW`.
- Consumes: `bundle.is_frozen()` (Task 1).
- Parser: `--cleanup-self` is a hidden flag (`help=argparse.SUPPRESS`).

- [ ] **Step 1: Write the failing tests.**
  - `test_uninstall_command_when_frozen_points_into_app_dir`: with `sys.frozen` set, the command is `app/uninstall.exe`, then the flags.
  - `test_copy_uninstaller_replaces_older_copy`: an older `uninstall.exe` holding `b"old"` is replaced by one holding `b"new"`.
  - `test_relaunch_outside_copies_and_starts_from_temp`, with a fake popen that records argv:
    - the copied file exists in `temp_dir`;
    - argv[0] is that copy;
    - `--cleanup-self` is appended;
    - the result is True.
  - `test_relaunch_outside_does_nothing_when_already_outside`: the result is False and popen isn't called.
  - `test_self_delete_command_quotes_paths_with_spaces_and_accents`: for `Path("C:/Users/Ana María/AppData/Local/Temp/memex-uninstall-1.exe")`, the script contains the path in double quotes exactly once per use, and contains no unquoted occurrence.
  - `test_shortcuts_step_copies_uninstaller_when_frozen`: when frozen, the shortcuts step creates `app/uninstall.exe` from `sys.executable` (a temp file in the test). From source it creates nothing.
  - `test_unpack_keeps_uninstaller`: on an update, `uninstall.exe` survives the cleanup of dropped payload files (`"uninstall.exe"` is in `KEEP`).
  - `test_main_uninstall_relaunches_when_inside_app_dir`: `main(["--uninstall", "--app-dir", X])`, while frozen with `sys.executable` under X, returns 0 without opening a window. `relaunch_outside` is monkeypatched to return True.
- [ ] **Step 2: Run** `uv run --group installer pytest tests/installer -q -k "uninstall or relaunch or self_delete or keeps_uninstaller"`. Expected: FAIL.
- [ ] **Step 3: Implement.** In `main`, the uninstall branch does this, frozen and Windows only:
  1. If `--cleanup-self` was not passed and `relaunch_outside(...)` returns True, return 0.
  2. Otherwise run the window.
  3. After it closes, if `--cleanup-self` was passed, start `self_delete_command(sys.executable)` detached.
- [ ] **Step 4: Run** the same command. Expected: PASS. Then run the full installer suite. Expected: all pass.
- [ ] **Step 5: Commit** "Run the frozen uninstaller from a temporary copy".

### Task 4: Two deferred minors that a release makes real

**Files:**
- Modify: `installer/ui/progress.py` (`_launch_detached`), `installer/choices.py` (`read_record`)
- Test: `tests/installer/test_progress_page.py`, `tests/installer/test_choices.py`

- [ ] **Step 1: Write the failing tests.**
  - `test_launch_uses_startfile_on_windows`: monkeypatch `os.startfile`, recording its argument; `_launch_detached(Path("C:/x (y) & z/launch.cmd"))` calls it with that path and never calls `subprocess.Popen` with `"cmd"`. Skip unless Windows.
  - `test_read_record_ignores_unknown_keys`: a record JSON with an extra `"future_field": 1` reads, with the known fields intact.
- [ ] **Step 2: Run** `uv run --group installer pytest tests/installer -q -k "startfile or unknown_keys"`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - `_launch_detached`: on Windows, `os.startfile(str(launcher))`.
  - `read_record`: filter `data` to `{f.name for f in fields(InstallRecord)}` before building the record.
- [ ] **Step 4: Run** the same command. Expected: PASS. Then run the installer suite. Expected: all pass.
- [ ] **Step 5: Commit** "Launch Memex with startfile; read install records from newer versions".

### Task 5: The build script

**Files:**
- Modify: `installer/build.py`, `.gitignore` (already ignores `installer/build/`, so check `dist`/`work` land under it)
- Create: `installer/assets/THIRD-PARTY-NOTICES.txt`, `installer/version_info.py` (helper that renders a PyInstaller version-resource file from `__version__`)
- Test: `tests/installer/test_build.py`

**Interfaces:**
- Consumes: the `bundle.BUNDLED_*` names (Task 1), `convert_fonts` (Task 2), `make_payload.build_payload(out, ref)`.
- Produces:
  - `UV_VERSION = "0.9.30"`.
  - `UV_SHA256`: the value from that release's `uv-x86_64-pc-windows-msvc.zip.sha256`, looked up when implementing.
  - `fetch_uv(cache: Path, *, download=urllib…) -> Path`: downloads once, verifies sha256, extracts `uv.exe`, and raises `BuildError` on a mismatch.
  - `check_release_ref(ref: str, *, git=…) -> None`: raises `BuildError` if the tree is dirty, if `ref` isn't a tag pointing at HEAD, or if the tag isn't `v{__version__}`. `--dev` skips this check and is allowed only without `--release`.
  - `pyinstaller_args(stage: Path, dist: Path, work: Path) -> list[str]`: onefile, windowed, `--name MemexSetup`, icon `installer/assets/memex.ico`, version file, `--add-data` for uv.exe, the payload, fonts and assets at the `BUNDLED_*` names, and `--exclude-module` for each forbidden top-level package. The entry is `installer/frozen_entry.py`.
  - `forbidden_modules(names: Iterable[str]) -> list[str]`: the names whose top-level package is forbidden.
  - `check_exe(exe: Path) -> None`: reads the onefile archive's table of contents with `PyInstaller.archive.readers` (CArchive, then the embedded PYZ). Raises if the exe is ≥ 150 MB or `forbidden_modules` is non-empty.
  - `main(argv)`: `--ref` (default `HEAD`), `--dev`, `--release`. Writes `installer/build/dist/MemexSetup.exe` and `installer/build/dist/SHA256SUMS.txt`.
- Build command, run in its own environment so the dev `.venv` keeps torch:
  `UV_PROJECT_ENVIRONMENT=installer/build/venv uv run --only-group release python -m installer.build --dev`

- [ ] **Step 1: Write the failing tests.**
  - `test_fetch_uv_rejects_wrong_hash`: a fake download returns bytes whose hash doesn't match, and `BuildError` is raised.
  - `test_fetch_uv_uses_cache`: a second call doesn't download.
  - `test_check_release_ref_refuses_dirty_tree`: uses a fake `git`.
  - `test_check_release_ref_refuses_tag_not_matching_version`.
  - `test_pyinstaller_args_bundles_everything_under_bundled_names`: every `BUNDLED_*` name appears in an `--add-data` destination, plus `--onefile`, `--windowed` and `--exclude-module torch`.
  - `test_forbidden_modules`: `["torch.nn", "PySide6.QtCore", "langchain_core.x", "installer.ui"]` gives `["torch.nn", "langchain_core.x"]`.
- [ ] **Step 2: Run** `uv run --group installer --group release pytest tests/installer/test_build.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the functions above, and write the notices file.
- [ ] **Step 4: Run** the same test command. Expected: PASS.
- [ ] **Step 5: Do a real dev build:** run the build command above.
  - Expected: `installer/build/dist/MemexSetup.exe` exists, is under 150 MB, `check_exe` passes, and the size is printed.
  - Record the build time and size in the ledger.
  - If `--only-group` together with `UV_PROJECT_ENVIRONMENT` doesn't behave as described, rule on the nearest equivalent that keeps a separate env, and ledger it.
- [ ] **Step 6: Commit** "Build MemexSetup.exe with PyInstaller".

### Task 6: Frozen end-to-end on this PC

Verification only, with no product code. Fix anything found with TDD in the task that owns it.

**Files:**
- Scratch: a pywinauto driver script in the session scratchpad, never committed. It drives the wizard through UI Automation: Next, folder choices, Install, Finish. If UI Automation can't reach the Qt widgets, the user clicks through instead, and the script only checks the results.

- [ ] **Step 1: Start the exe** (`installer/build/dist/MemexSetup.exe`).
  - Expected: the window opens in under 10 s, in Inter and Fira Code (compare against the Part 2 screenshots).
  - The check page passes.
- [ ] **Step 2: Install** into `%USERPROFILE%\memex-e2e\app`, with the data folder `...\data`, the low tier and one test folder.
  - Expected:
    - every step finishes;
    - `app\uninstall.exe` exists;
    - the HKCU `UninstallString` points at it;
    - Memex launches from the Start-menu shortcut;
    - Memex answers the Zephyr test question with a citation.
- [ ] **Step 3: Update** by running the exe again over the install.
  - Expected: the wizard detects the update, it finishes, the data is untouched, and `uninstall.exe` is replaced.
- [ ] **Step 4: Run the real UninstallString,** exactly as *Installed apps* would, and click Uninstall.
  - Expected: the app folder is gone entirely, the HKCU entry and shortcuts are gone, and the data is kept.
  - Within about 30 s, no `memex-uninstall-*.exe` is left in `%TEMP%`.
- [ ] **Step 5: Clean up** `%USERPROFILE%\memex-e2e` and the processes started for the test. Ledger the results.

### Task 7: Clean-machine test in Windows Sandbox

Needs the user: Windows Sandbox switched on, which takes admin rights and a reboot.

**Files:**
- Create: `installer/sandbox/memex-test.wsb`, `installer/sandbox/nvidia-smi-stub.cs`, `installer/sandbox/README.md`

**What they hold:**
- **`memex-test.wsb`:**
  - Maps `installer\build\dist` read-only and `installer\sandbox` read-only.
  - Sets `MemoryInMB` to 8192.
  - Its `LogonCommand` compiles the stub with the in-box `csc.exe` (`%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe`) into `C:\stub\nvidia-smi.exe`, and puts `C:\stub` on the user PATH.
- **`nvidia-smi-stub.cs`:** prints `NVIDIA GeForce RTX 4060, 8188 MiB, 581.57` for the query that `system_check` sends.
- **`README.md`:** the manual steps. Sandbox has no NVIDIA driver, so the stub stands in for the hardware check only. The installed Memex isn't expected to answer questions inside Sandbox, because that needs the GPU.

- [ ] **Step 1: Ask the user** to confirm Sandbox is on. `Test-Path $env:windir\System32\WindowsSandbox.exe` must return True.
- [ ] **Step 2: Open the `.wsb`, run `MemexSetup.exe` from the mapped folder,** and go through the wizard with the defaults.
  - Expected:
    - the check page shows the stub GPU and the low tier;
    - Ollama is missing, so it's downloaded and installed silently: no Ollama window needs a click, which proves `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP-`;
    - Python, the libraries and all three models finish;
    - the shortcuts appear.
- [ ] **Step 3: Uninstall** from *Settings → Apps → Installed apps*.
  - Expected: the app folder is gone, the entry is gone, and `%TEMP%` has no leftover copy.
- [ ] **Step 4: Ledger the results,** including the total install time on a cold cache.
- [ ] **Step 5: Commit** "Add the Windows Sandbox clean-machine test".

### Task 8: README, release notes and the v0.1.0 release

**Files:**
- Modify: `README.md` (new *Install* section above *Getting started*, a Download button linking to `https://github.com/CaptainBlue793/Memex/releases/latest/download/MemexSetup.exe`, the requirements table from the spec, the SmartScreen steps, Troubleshooting keyed to `memex doctor`, and the updated test count)
- Create: `docs/releasing.md` (the release checklist: bump `__version__`, tag, `--release` build, Sandbox test, `gh release create`)

- [ ] **Step 1: Write the README section and `docs/releasing.md`.** Commit "Add install instructions and the release checklist".
- [ ] **Step 2: Ask the user before anything public.** Tagging `v0.1.0`, pushing the tag and creating the GitHub release are outward-facing.
- [ ] **Step 3: After a yes:**
  1. `git tag v0.1.0`
  2. Build with `--release --ref v0.1.0`.
  3. Push main and the tag.
  4. `gh release create v0.1.0 installer/build/dist/MemexSetup.exe installer/build/dist/SHA256SUMS.txt installer/assets/THIRD-PARTY-NOTICES.txt --title "Memex 0.1.0" --notes-file <notes>`.
  - Expected: the README's download link serves the exe. Check with `curl -sIL` that it ends in 200 and the size matches.
