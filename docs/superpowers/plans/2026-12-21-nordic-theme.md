# Nordic Theme Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give Memex a Nordic light theme and a dark twin, chosen from the Windows setting with a System · Light · Dark override, across the Streamlit app and the installer.

**Architecture:** One standard-library palette (`utils/palette.py`) holds both modes. The app's CSS `:root`, Streamlit's own theme options (set at runtime) and the installer's QSS are all generated from it. `utils/appearance.py` decides the mode (saved preference in `.env`, else the OS setting).

**Tech Stack:** Python 3.12, Streamlit 1.36.0, Altair 5.5, PySide6-Essentials 6.12, pytest (+ pytest-qt).

**Spec:** `docs/superpowers/specs/2026-12-21-nordic-theme-design.md`

## Global Constraints

- Streamlit stays pinned at `1.36.0`; the private `st._config.set_option` is used in exactly one function.
- `utils/palette.py` and `utils/appearance.py`: standard library only (the installer imports them; it must not import Streamlit or any `installer/build.py` `FORBIDDEN` module).
- No colour literal (`#…`, `rgb(`, `rgba(`, `hsl(`) in `ui/*.py` or `installer/ui/*.py`; colours live only in `utils/palette.py`. `.streamlit/config.toml` holds generated light defaults, checked by a test.
- Contrast (WCAG): body text ≥ 4.5:1 on every surface it sits on; chart marks ≥ 3:1. The logo is exempt.
- Fonts: Inter and Fira Code only, bundled; nothing from the network.
- No layout changes beyond the new switch; gradients removed (flat `heading` titles).
- Test command: `uv run --group installer --group release pytest tests -q` — 856 pass before this work; all must pass after.

## Review Focus

1. A hand-edited `.env` with `MEMEX_THEME=Dark ` or `LIGHT` → honoured (case and whitespace ignored); `MEMEX_THEME=blue` → System. *(Task 4)*
2. Windows flips mode while the user submits a chat question → no rerun, the question is answered, the new mode shows at the next interaction. *(Task 6)*
3. Opening Analytics right after switching mode → charts use the same mode as the page's CSS, never the other one. *(Task 5)*
4. `gsettings` missing or hanging, registry key missing (older Windows) → light, within 2 s, no exception. *(Task 4)*
5. First time the switch is used on a fresh install, before any `.env` exists or its folder exists → the file and folder are created. *(Task 2)*

---

### Task 1: Spike — prove the runtime theme switch (throwaway, not committed)

**Files:** a scratch script outside the repo only.

- [ ] **Step 1:** Write a throwaway Streamlit 1.36 script with a chat input, a button, a selectbox, an expander, a dataframe and a radio *Light / Dark*. The radio's `on_change` sets `theme.base`, `theme.primaryColor`, `theme.backgroundColor`, `theme.secondaryBackgroundColor`, `theme.textColor` via `st._config.set_option(...)` with the Nordic values from the spec's table.
- [ ] **Step 2:** Run it with `uv run streamlit run <script>` and flip the radio. Record: (a) do the native widgets change mode without a browser reload? (b) does the change appear on the run that the callback triggers, or only after an extra `st.rerun()`? (c) any visible flash?
- [ ] **Step 3:** Also check that starting with `--theme.base dark …` flags shows dark from the first paint.
- [ ] **Step 4 — gate:** if (a) fails, **stop and report to the user** (the fallback, "applies at next launch", is their decision). Otherwise note the answer to (b) in Task 6's Step 3 before starting it, and delete the scratch script.

---

### Task 2: One `.env` writer

**Files:**
- Modify: `utils/paths.py` (add two functions)
- Modify: `installer/choices.py:125-145` (re-export instead of define)
- Modify: `ui/model_setup.py` `save_model_config`, `main.py` `install_models_interactive` (use `save_env`)
- Test: `tests/test_paths.py`

**Interfaces:**
- Produces: `update_env_text(existing: str, values: dict[str, str]) -> str` (today's `installer.choices.update_env`, moved verbatim with `_ENV_KEY`); `save_env(values: dict[str, str]) -> None` — reads `env_file()` if present, applies `update_env_text`, creates the parent folder, writes UTF-8, and sets `os.environ[k] = v` for each value.
- `installer.choices.update_env` stays importable (`from utils.paths import update_env_text as update_env`), so `installer/steps.py` and `tests/installer/test_choices.py` are untouched.

- [ ] **Step 1: Write the failing tests** in `tests/test_paths.py`:
  - `test_save_env_keeps_other_lines` — `.env` = `"# note\nOLLAMA_MODEL=a\nX=1\n"`, `save_env({"OLLAMA_MODEL": "b", "MEMEX_THEME": "dark"})` → file is `"# note\nOLLAMA_MODEL=b\nX=1\nMEMEX_THEME=dark\n"` and `os.environ["MEMEX_THEME"] == "dark"`.
  - `test_save_env_creates_the_file_and_folder` *(Review Focus 5)* — `MEMEX_HOME` set to `tmp_path / "missing" / "data"`; after `save_env({"MEMEX_THEME": "light"})` the file exists with `MEMEX_THEME=light`.
  - Use `monkeypatch` for `MEMEX_HOME` and the environment.
- [ ] **Step 2:** Run `uv run pytest tests/test_paths.py -q` → FAIL (`save_env` not defined).
- [ ] **Step 3:** Implement both functions in `utils/paths.py`; switch `installer/choices.py`, `save_model_config` and `install_models_interactive` to them (their behaviour is unchanged: same keys, same file).
- [ ] **Step 4:** Run `uv run --group installer pytest tests/test_paths.py tests/installer/test_choices.py tests/test_startup.py -q` → PASS.
- [ ] **Step 5: Commit** `git commit -m "Write .env through one shared helper"`

---

### Task 3: The palette

**Files:**
- Create: `utils/palette.py`
- Test: `tests/test_palette.py`

**Interfaces:**
- Produces: `MODES = ("light", "dark")`; `LIGHT: dict[str, str]`, `DARK: dict[str, str]`; `palette(mode: str) -> dict[str, str]` (a copy; `ValueError` for any other mode); `streamlit_theme(mode: str) -> dict[str, str]` with exactly the keys `base, primaryColor, backgroundColor, secondaryBackgroundColor, textColor` (`base` = the mode; the others = `accent-3`, `bg`, `panel`, `text`); `streamlit_flags(mode: str) -> list[str]` = `["--theme.base", mode, "--theme.primaryColor", …]` in that key order.
- Token names: exactly today's `:root` colour roles in `ui/styles.py` **minus** `accent-title`, plus `shadow-sm`, `shadow-md`, `shadow-lg` (values are full `box-shadow` strings; light = soft low-alpha slate, dark = `none` or near-none).
- Values pinned by the spec (light / dark): `bg #F8FAFC / #0B1220`, `panel #EEF2F6 / #111A2B`, `card #FFFFFF / #172235`, `border #DCE3EA / #24324A`, `heading #0F172A / #F1F5F9`, `text #1E293B / #E2E8F0`, `text-muted #5B6779 / #94A3B8`, `accent-3 #2F5BD3 / #7AA2FF`, `accent-tint #E8EEFC / #1A2A4A`, `on-accent #FFFFFF / #0B1220`, `ok-fg #2E7D4F / #6FCF97`. Derive the rest to pass Step 1's tests.

- [ ] **Step 1: Write the failing tests** in `tests/test_palette.py` (include a 15-line WCAG `contrast(a, b)` helper for `#RRGGBB`):
  - `test_both_modes_have_the_same_tokens` — `LIGHT.keys() == DARK.keys()`, and `"accent-title" not in LIGHT`.
  - `test_pinned_values` — the eleven pairs above.
  - `test_text_reads_on_every_surface[mode]` — for `heading, text, text-dim, text-muted, text-faint, accent-3` × `bg, panel, card`: `contrast ≥ 4.5`.
  - `test_accent_pairs_read[mode]` — `on-accent` on `accent-3` ≥ 4.5; `accent-3` on `accent-tint` ≥ 4.5; `ok-fg` on `ok-bg`, `busy-fg` on `busy-bg`, `err-fg` on `err-bg`, `ok-fg` on `panel` ≥ 4.5.
  - `test_chart_marks_stand_out[mode]` — `series-1`, `series-2` on `bg` and `card` ≥ 3.0.
  - `test_accent_ordering[mode]` — `contrast(accent-1,bg) ≥ contrast(accent-2,bg) ≥ contrast(accent-3,bg) ≥ contrast(accent-4,bg)`.
  - `test_streamlit_theme_and_flags` — `streamlit_theme("dark")["backgroundColor"] == "#0B1220"`, `["base"] == "dark"`; `streamlit_flags("light")[:2] == ["--theme.base", "light"]`; `palette("blue")` raises `ValueError`.
  - `test_standard_library_only` — the module's imports (parse with `ast`) are all in `sys.stdlib_module_names`.
- [ ] **Step 2:** Run `uv run pytest tests/test_palette.py -q` → FAIL (module missing).
- [ ] **Step 3:** Write `utils/palette.py`: the two dicts (one comment per group explaining the role, carried over from `ui/styles.py`'s `:root` comments, rewritten for light/dark), then the three functions.
- [ ] **Step 4:** Validate `series-1`/`series-2` as a pair in both modes against `bg` and `card` for normal vision and protan/deutan/tritan simulation using the `dataviz` skill's validator; record the worst ΔE per mode in the palette comment.
- [ ] **Step 5:** Run `uv run pytest tests/test_palette.py -q` → PASS.
- [ ] **Step 6: Commit** `git commit -m "Add the Nordic light and dark palette"`

---

### Task 4: Choosing the mode

**Files:**
- Create: `utils/appearance.py`
- Test: `tests/test_appearance.py`

**Interfaces:**
- Consumes: `utils.paths.save_env` (Task 2).
- Produces: `PREFERENCES = ("system", "light", "dark")`; `system_mode() -> str` ("light" | "dark"); `preference() -> str` (from `os.environ["MEMEX_THEME"]`, stripped and lower-cased; anything else → `"system"`); `save_preference(value: str) -> None` (`ValueError` outside `PREFERENCES`; writes via `save_env({"MEMEX_THEME": value})`); `resolved_mode() -> str`.
- `system_mode()`: Windows → `winreg` `HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize`, value `AppsUseLightTheme` (0 → dark, else light). Linux → `subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"], timeout=2, capture_output=True, text=True)`; `"prefer-dark"` in stdout → dark. Any `OSError`, `subprocess.SubprocessError`, missing key or other platform → `"light"`.

- [ ] **Step 1: Write the failing tests:**
  - `test_registry_light_dark_and_missing` — monkeypatch a fake `winreg` (and `sys.platform = "win32"`): value 1 → light, 0 → dark, `OpenKey` raising `FileNotFoundError` → light *(Review Focus 4)*.
  - `test_gsettings_dark_missing_and_hanging` — `sys.platform = "linux"`; fake `subprocess.run` returning `"'prefer-dark'\n"` → dark; raising `FileNotFoundError` → light; raising `subprocess.TimeoutExpired` → light *(Review Focus 4)*; assert the call passed `timeout=2`.
  - `test_preference_is_forgiving` *(Review Focus 1)* — `"Dark "` → dark, `"LIGHT"` → light, `"blue"` → system, unset → system.
  - `test_save_preference_round_trip` — `MEMEX_HOME` = tmp; `save_preference("dark")` → `preference() == "dark"` and the `.env` holds `MEMEX_THEME=dark`; `save_preference("blue")` raises `ValueError`.
  - `test_resolved_mode` — preference light/dark wins; system → whatever `system_mode` returns (monkeypatched).
  - `test_standard_library_only` — as in Task 3.
- [ ] **Step 2:** Run `uv run pytest tests/test_appearance.py -q` → FAIL.
- [ ] **Step 3:** Implement `utils/appearance.py`.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5: Commit** `git commit -m "Choose light or dark from Windows or the saved preference"`

---

### Task 5: The app's CSS from the palette, gradients gone

**Files:**
- Modify: `ui/styles.py` (`:root` block at lines 57–140 removed; gradient rules at ~175–195, 347–385, 587–595; header comment 1–32; `css_token` and `inject_css` at 742–762)
- Modify: `ui/analytics.py` (no change to call sites expected; `css_token(name)` keeps working)
- Modify: `.streamlit/config.toml` (`[theme]` = `streamlit_theme("light")`, header comment rewritten)
- Test: `tests/test_styles.py` (new), `tests/test_analytics.py` (replace `TestCssToken`)

**Interfaces:**
- Consumes: `utils.palette.palette`, `streamlit_theme` (Task 3).
- Produces: `LAYOUT_TOKENS = {"radius-sm": "8px", "radius": "12px"}` (the only non-colour variables today's `:root` holds); `root_css(mode: str) -> str` (`":root {\n    --bg: #…;\n …}"` for every palette token, then every `LAYOUT_TOKENS` entry); `inject_css(mode: str) -> None` (sets the active mode, then `st.markdown("<style>" + root_css(mode) + rules + "</style>")`); `active_mode() -> str` (the mode of the last `inject_css`, default `"light"`); `css_token(name: str, mode: str | None = None) -> str` (`mode=None` → `active_mode()`; `KeyError` for unknown names). `MEMEX_CSS` keeps only the rules (no `:root`, no `<style>` wrapper).
- Flat styling: every rule that used `var(--accent-title)` with `-webkit-background-clip: text` becomes `color: var(--heading)` (drop the clip/background/`width: fit-content` gradient workarounds); `.memex-header::after` becomes a 1px `var(--border)` hairline.

- [ ] **Step 1: Write the failing tests** in `tests/test_styles.py`:
  - Colour literal, here and in Task 7, means a match for `#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b|rgba?\(|hsla?\(` (six or eight hex digits, so CSS/QSS selectors such as `#bad` never match).
  - `test_no_colour_literals_in_the_rules` — `MEMEX_CSS` has no colour literal, and contains no `:root` and no `accent-title`.
  - `test_every_variable_exists[mode]` — each `var(--x)` in `MEMEX_CSS` is a key of `palette(mode)` or of `LAYOUT_TOKENS`.
  - `test_root_css_carries_every_token` — `root_css("dark")` contains `--bg: #0B1220;`, `--radius: 12px;` and one line per palette key.
  - `test_config_toml_matches_the_light_theme` — parse `.streamlit/config.toml` with `tomllib`; `[theme]` equals `streamlit_theme("light")`.
  - `test_no_colour_literals_in_ui_modules` — no colour literal in any `ui/*.py` other than `styles.py` (whose rules the first test covers).
  - In `tests/test_analytics.py`, replace `TestCssToken` with: `test_css_token_follows_the_injected_mode` *(Review Focus 3)* — monkeypatch `st.markdown`; `inject_css("dark")` → `css_token("bg") == "#0B1220"`; `inject_css("light")` → `"#F8FAFC"`; `css_token("bg", "dark") == "#0B1220"` regardless; unknown token → `KeyError`; and the chart tokens list check from today against `palette("light")`.
- [ ] **Step 2:** Run `uv run pytest tests/test_styles.py tests/test_analytics.py -q` → FAIL.
- [ ] **Step 3:** Rework `ui/styles.py` as in *Interfaces*; rewrite the header comment (palette is the source of truth, role names, accent ordering, why there are no gradients). Update `.streamlit/config.toml`. In `ui/app.py:94`, change `inject_css()` to `inject_css(resolved_mode())` for now (Task 6 replaces it).
- [ ] **Step 4:** Run the two test files → PASS, then the full suite → PASS.
- [ ] **Step 5: Commit** `git commit -m "Build the app's CSS from the palette and drop the gradients"`

---

### Task 6: Streamlit follows the mode; the sidebar switch; no flash at launch

**Files:**
- Create: `ui/theme.py`
- Modify: `ui/app.py:94` (theme before CSS), `ui/app.py` `_render_sidebar` (switch just above the footer note)
- Modify: `main.py` `launch_streamlit` (add flags)
- Test: `tests/test_ui_theme.py`, `tests/test_startup.py`

**Interfaces:**
- Consumes: `resolved_mode`, `preference`, `save_preference` (Task 4); `streamlit_theme`, `streamlit_flags` (Task 3); `inject_css` (Task 5).
- Produces:
  - `plan_theme(sent: str, wanted: str, override_changed: bool) -> tuple[str, bool, bool]` — returns `(css_mode, set_options, rerun)`: `set_options = sent != wanted`; `rerun = set_options and override_changed`; `css_mode = wanted if rerun else sent`. Pure.
  - `sent_mode() -> str` — `st._config.get_option("theme.base")` if it is `"light"`/`"dark"`, else `"light"`.
  - `set_streamlit_theme(mode: str) -> None` — the only use of `st._config.set_option`, one call per `streamlit_theme(mode)` item, with a comment saying why (Streamlit 1.36 re-sends the theme with every script run).
  - `prepare_theme() -> str` — calls `plan_theme(sent_mode(), resolved_mode(), st.session_state.pop("appearance_changed", False))`, applies it (`st.rerun()` when asked), returns `css_mode`.
  - `render_appearance_switch() -> None` — `st.sidebar.radio("Appearance", ["System", "Light", "Dark"], horizontal=True, key="appearance", index=<from preference()>, on_change=…)`; the callback calls `save_preference(<lower-cased choice>)` and sets `st.session_state["appearance_changed"] = True`.
- `ui/app.py:94` becomes `inject_css(prepare_theme())`. `launch_streamlit` appends `streamlit_flags(resolved_mode())` to `cmd`.

- [ ] **Step 1: Write the failing tests:**
  - `test_plan_theme` — table: `("light","light",False) → ("light",False,False)`; `("light","dark",True) → ("dark",True,True)`; *(Review Focus 2)* `("light","dark",False) → ("light",True,False)` (Windows changed: set for next run, no rerun, CSS stays with what Streamlit was sent).
  - `test_switch_saves_the_choice` — with Streamlit's `AppTest` (`streamlit.testing.v1`) on a tiny script that calls `render_appearance_switch()`: choosing "Dark" writes `MEMEX_THEME=dark` to the temp `.env` and sets `appearance_changed`.
  - In `tests/test_startup.py`: `test_launch_passes_theme_flags` — patch `subprocess.Popen` and `main.resolved_mode` → `"dark"` (`main.py` imports `resolved_mode` and `streamlit_flags` by name, after its existing `load_env()` call); the command contains `"--theme.base", "dark"`.
- [ ] **Step 2:** Run `uv run pytest tests/test_ui_theme.py tests/test_startup.py -q` → FAIL.
- [ ] **Step 3:** Implement `ui/theme.py` and wire `ui/app.py` and `main.py`. If Task 1 found that the callback's options already apply on the triggered run, keep `rerun` as specified anyway (it is harmless) unless it caused a visible double paint in the spike — then set `rerun` to `False` in `plan_theme` and update the test table.
- [ ] **Step 4:** Run → PASS; full suite → PASS.
- [ ] **Step 5: Manual check** — `uv run python main.py`; with Windows in light then dark: the app opens in the matching mode with no flash; the switch flips chat input, buttons, selects, expanders, popovers and the analytics charts together; the setup and *Ready to index* screens follow the saved choice; changing Windows mode while open shows at the next click.
- [ ] **Step 6: Commit** `git commit -m "Follow Windows light or dark, with a sidebar override"`

---

### Task 7: The installer and uninstaller

**Files:**
- Modify: `installer/ui/tokens.py` (no `TOKENS`; `stylesheet` takes a mode; tick SVG)
- Modify: `installer/ui/theme.py` (`GradientTitle` → `PageTitle`; add `window_mode`)
- Modify: `installer/ui/pages.py:19,71`, `installer/ui/window.py:60-63`, `installer/ui/uninstall.py:28-37`
- Delete: `installer/assets/check.svg`
- Test: `tests/installer/test_theme.py`, `tests/installer/test_theme_qt.py`

**Interfaces:**
- Consumes: `utils.palette.palette` (Task 3); `utils.appearance.system_mode` (Task 4).
- Produces:
  - `stylesheet(mode: str, sans: str = "Inter", mono: str = "Fira Code", check_icon: str | None = None) -> str` — today's rules, reading `palette(mode)`.
  - `tick_svg(mode: str) -> str` — today's check path with `stroke` = `palette(mode)["on-accent"]`.
  - `tick_icon(mode: str) -> Path` — writes `tick_svg(mode)` to `Path(tempfile.gettempdir()) / f"memex-check-{mode}.svg"` and returns it.
  - `window_mode() -> str` (in `theme.py`) — `QGuiApplication.styleHints().colorScheme()`: `Dark` → `"dark"`, `Light` → `"light"`, `Unknown` → `system_mode()`.
  - `PageTitle(QLabel)` — bold, 18 px, objectName `"title"`, coloured by the QSS (`#title { color: heading }`).
- `SetupWindow` and `UninstallWindow`: `mode = window_mode()`; `self.setStyleSheet(stylesheet(mode, sans, mono, tick_icon(mode).as_posix()))`.

- [ ] **Step 1: Write the failing tests:**
  - `test_stylesheet_uses_only_the_palette[mode]` — every `#RRGGBB` in `stylesheet(mode)` is a value of `palette(mode)`; `"#title"` is styled.
  - `test_stylesheet_styles_the_named_widgets[mode]` — today's selector list, per mode.
  - `test_tick_matches_the_accent_text[mode]` — `palette(mode)["on-accent"] in tick_svg(mode)`; `tick_icon(mode).read_text() == tick_svg(mode)`; `stylesheet(mode, check_icon="C:/x/t.svg")` contains `image: url(C:/x/t.svg)`.
  - `test_page_title_is_flat` (Qt) — `PageTitle("Welcome to Memex")` is bold, 18 px, objectName `"title"`.
  - `test_window_mode_falls_back` (Qt) — monkeypatch `styleHints().colorScheme` to return `Unknown` and `system_mode` → `"dark"`: `window_mode() == "dark"`.
  - `test_installer_modules_have_no_colour_literals` — no colour literal (as defined in Task 5) in `installer/ui/*.py`.
  - Delete `test_tokens_match_the_app` and `test_gradient_title_paints`.
- [ ] **Step 2:** Run `uv run --group installer pytest tests/installer -q` → FAIL.
- [ ] **Step 3:** Implement; rewrite `tokens.py`'s docstring (palette is the source of truth). Delete `installer/assets/check.svg`.
- [ ] **Step 4:** Run `uv run --group installer pytest tests/installer -q` → PASS; then `uv run --group installer python -m installer --help` still prints help without opening a window.
- [ ] **Step 5: Manual check** — run the wizard from source (`uv run --group installer python -m installer`) with Windows in light, then dark: rail, pills, cards, checkboxes (tick visible on the blue fill), buttons and the uninstaller window all match the mockup.
- [ ] **Step 6: Build check** — `set UV_PROJECT_ENVIRONMENT=installer/build/venv` then `uv run --only-group release python -m installer.build` (not `--release`) succeeds: the exe stays under 150 MB and contains no forbidden module.
- [ ] **Step 7: Commit** `git commit -m "Theme the installer and uninstaller from the palette"`

---

### Task 8: Docs and screenshots

**Files:**
- Modify: `README.md` (*Using Memex*: one short subsection), `images/screenshot-chat.png`, `images/screenshot-analytics.png`

- [ ] **Step 1:** Add under *Using Memex* an *Appearance* subsection: Memex follows Windows' light or dark setting; the sidebar's *System · Light · Dark* switch overrides it and is remembered.
- [ ] **Step 2:** With Memex running in light mode on the dev PC, re-take both screenshots at the same size as today's files (check with PIL), replacing them in place.
- [ ] **Step 3:** Run the full suite: `uv run --group installer --group release pytest tests -q` → all pass (856 minus the two deleted tests, plus the new ones).
- [ ] **Step 4: Commit** `git commit -m "Document the light and dark modes; new screenshots"`
