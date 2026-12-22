# Split screen and starter questions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Split Memex into a left half (Chats · Analytics · Settings tabs, opening on Settings) and a
right half (the chat, with six starter tiles), and give every tile a correct, instant answer.

**Architecture:** The left half is Streamlit's own sidebar forced to 50 % of the window with CSS; a
horizontal radio styled as a tab bar picks what it shows; the chat stays in the main area so its
input stays pinned. The tile answers are rule-routed like today's meta answers: new `projects` and
`recent` intents answered by an `OverviewResponder` built on a pure `find_projects`, and the meta
answer learns to count one file type. No AI call, no GPU.

**Tech Stack:** Python 3.12, Streamlit 1.36 (AppTest for UI tests), LangGraph, SQLite manifest,
pytest. Browser checks with Playwright against the running app.

**Spec:** `docs/superpowers/specs/2026-12-22-split-screen-design.md`

## Global Constraints

- `streamlit==1.36.0` stays pinned; no new dependencies.
- No colour literal in any UI module; colours come from `utils/palette.py` via `var(--…)`
  (`tests/test_styles.py` enforces this).
- New answers: no AI call, no graphics card; under one second on a ~3,000-file index.
- No question or answer text is ever written to the log.
- No personal names (FrameSmith, ArxivLens, the developer's folders) in text users see.
- The manifest stores paths as `str(Path)` (native separators): compare paths with `pathlib`,
  never with string prefixes.
- Full suite: `uv run --group installer --group release pytest tests/ -q` — green at the end of
  every task (922 tests at the start).
- Branch `feature/split-screen`. Every commit message ends with:
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` and
  `Claude-Session: https://claude.ai/code/session_01UHQD9vS6kZdU279ZywhE9B`.

## Review Focus

1. **Indexing finishes while the Settings tab is closed** — the "still reading your files" banner
   must still go away by itself: the finish-and-rerun fragment has to run on every tab (Task 2).
2. **A filter chosen on Chats, then another tab opened** — the next question is still filtered and
   the chat says so (Tasks 1–2).
3. **A watched root (the home folder) with a stray `package.json` or `.git`** — must not swallow
   every project into one (Task 7).
4. **Files deleted since indexing** (no modified time) — projects, recent work and counts skip
   them instead of failing (Tasks 8–9).
5. **Tile questions typed by hand in other forms** ("HOW MANY PROJECTS DO I HAVE", no question
   mark, "list my projects") — same answer as the tile (Task 6).

---

# Part 1 — the split screen

### Task 1: Search filters that apply whichever tab is open

**Files:**
- Modify: `ui/components.py` (`render_filters` at ~401–462; new `filters_from_state`, `render_filter_note`)
- Modify: `ui/app.py` (`_render_sidebar`: draw with `render_filters`, read with `filters_from_state`)
- Create: `tests/test_filters_ui.py`

**Interfaces:**
- Produces:
  - `filters_from_state(state: Mapping[str, object], today: date | None = None) -> RetrievalFilters`
    — reads `filter_extensions`, `filter_folders`, `filter_modified` (missing key = not filtered);
    the date cutoff is local midnight `days` before `today` (today's logic, moved here).
  - `render_filters(manifest: Manifest, total_files: int) -> None` — draws the three widgets and
    the "Filtering · …" note in the sidebar; returns nothing now.
  - `render_filter_note(filters: RetrievalFilters) -> None` — draws
    `<div class="memex-filter-active">Filtering · {filters.describe()}</div>` where it is called;
    nothing when `not filters.active`.

- [ ] **Step 1: Write the failing tests** in `tests/test_filters_ui.py`

```python
from datetime import date, datetime
from streamlit.testing.v1 import AppTest
from ui.components import filters_from_state

def test_nothing_chosen_means_no_filter():
    assert not filters_from_state({}).active

def test_filters_come_from_the_widget_keys():
    f = filters_from_state({"filter_extensions": [".md"], "filter_folders": ["C:/notes"],
                            "filter_modified": "Past week"}, today=date(2026, 12, 22))
    assert f.extensions == (".md",) and f.folders == ("C:/notes",)
    assert f.modified_after == datetime(2026, 12, 15).timestamp()

def test_any_time_has_no_date_limit():
    assert filters_from_state({"filter_modified": "Any time"}).modified_after is None

def _note_app(extensions):
    from agents.query_agent import RetrievalFilters
    from ui.components import render_filter_note
    render_filter_note(RetrievalFilters(extensions=tuple(extensions)))

def test_note_only_when_filtering():
    on = AppTest.from_function(_note_app, args=([".md"],), default_timeout=30).run()
    assert any("Filtering · .md" in m.value for m in on.markdown)
    off = AppTest.from_function(_note_app, args=([],), default_timeout=30).run()
    assert not off.markdown
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest tests/test_filters_ui.py -q`
Expected: FAIL — `ImportError: cannot import name 'filters_from_state'`

- [ ] **Step 3: Implement** `filters_from_state` and `render_filter_note`; make `render_filters`
  draw only; in `ui/app.py` keep the current layout but take the filters from
  `filters_from_state(st.session_state)` when the view is Chat (still inactive on Analytics for now).

- [ ] **Step 4: Run the new tests and the full suite**

Run: `uv run pytest tests/test_filters_ui.py -q` then the full suite.
Expected: all PASS.

- [ ] **Step 5: Commit** — `git commit -m "Read the search filters from session state"`

---

### Task 2: The left half's tabs, opening on Settings, with the chat always beside them

**Files:**
- Modify: `ui/app.py` — replace `VIEWS` / `_render_sidebar` with `LEFT_TABS` / `_render_left_half`;
  `_render_index_panel` gains `show: bool`; remove the "Memex" page header in `main()`; the chat is
  drawn on every tab; `render_filter_note(filters)` after the messages
- Modify: `ui/components.py` — `render_indexing_banner` text: "Progress is in Settings."
- Modify: `tests/test_startup.py`

**Interfaces:**
- Consumes: `filters_from_state`, `render_filters`, `render_filter_note` (Task 1).
- Produces: `LEFT_TABS = ("Chats", "Analytics", "Settings")`; the tab radio has key `"left_tab"`,
  `horizontal=True`, label collapsed, default `"Settings"`, and is drawn inside a
  `st.sidebar.container()` whose first element is `<span class="memex-tabs"></span>` (Task 5 styles
  it). `"left_tab"` joins `_FILTER_KEYS`' re-assignment in `_init_session` so a run that skips the
  sidebar (model setup) doesn't reset it.

Tab contents (spec, "Part 1"): logo + tagline above the tabs on every tab.
**Chats:** `render_chat_list`, the "Delete this chat" popover (when a saved chat is open),
`render_filters`. **Analytics:** `with st.sidebar: render_analytics(manifest, vector_store)`.
**Settings:** Models (+ "Change models"), the index panel, Actions (Re-index, Health check),
`render_appearance_switch()`. The footnote ("100% local …") on every tab.
`_render_index_panel(..., show=tab == "Settings")`: the fragment always runs (so a finished index
still triggers its one `st.rerun()`); it only draws when `show`.

- [ ] **Step 1: Write the failing tests** (add to `tests/test_startup.py`; add a `.md` file to the
  index in `_build_index` so the file-type facet exists:
  `manifest.upsert_file(str(Path(machine.db).parent / "note.md"), "h", 1, ".md", 1)`)

```python
def _tab(app, name):
    app.sidebar.radio(key="left_tab").set_value(name).run()
    assert not app.exception
    return app

def test_left_half_opens_on_settings(chatting):
    app = _open()
    assert app.sidebar.radio(key="left_tab").value == "Settings"
    assert _button(app, "Re-index") and _button(app, "Change models")
    assert app.sidebar.radio(key="appearance")

@pytest.mark.parametrize("tab", ["Chats", "Analytics", "Settings"])
def test_chat_stays_beside_every_tab(chatting, tab):
    app = _tab(_open(), tab)
    _ask(app, "one")
    assert _conversation(app) == ["one", "Answer to one"]
    assert app.sidebar.radio(key="left_tab").value == tab

def test_chats_tab_holds_the_chats_and_filters(chatting):
    app = _tab(_open(), "Chats")
    assert _button(app, "New chat")
    app.sidebar.multiselect(key="filter_extensions")          # raises if missing
    assert not [b for b in app.sidebar.button if "Re-index" in b.label]

def test_filters_still_apply_when_their_tab_is_closed(chatting):
    app = _tab(_open(), "Chats")
    app.sidebar.multiselect(key="filter_extensions").set_value([".md"]).run()
    _tab(app, "Settings")
    _ask(app, "one")
    assert chatting.graph.stream.call_args.args[2].extensions == (".md",)
    assert any("Filtering · .md" in m.value for m in app.markdown)

def test_index_progress_is_watched_from_every_tab(slow_index):
    app = _open()
    with patch.object(st, "experimental_fragment", wraps=st.experimental_fragment) as fragment:
        _tab(app, "Chats")
    assert any(c.kwargs.get("run_every") for c in fragment.call_args_list)
    slow_index.release()
```

  Update the existing tests: `test_new_chat_keeps_the_old_one_in_the_list`,
  `test_older_chats_stay_reachable` and `test_delete_needs_confirming_and_is_permanent` call
  `_tab(app, "Chats")` after `_open()`. Rewrite
  `test_appearance_switch_keeps_the_other_sidebar_choices`: choose `.md` on Chats, go to Settings,
  switch Appearance to Dark, then assert the tab is still `"Settings"` and
  `app.session_state["filter_extensions"] == [".md"]`.

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest tests/test_startup.py -q`
Expected: FAIL — `KeyError` for widget key `left_tab`.

- [ ] **Step 3: Implement** the tabs, contents and `show` flag as above.

- [ ] **Step 4: Run `tests/test_startup.py`, then the full suite** — Expected: all PASS.

- [ ] **Step 5: Commit** — `git commit -m "Put Chats, Analytics and Settings in tabs beside the chat"`

---

### Task 3: Analytics laid out for the left half

**Files:**
- Modify: `ui/analytics.py` — `render_analytics` (~327–431)
- Test: `tests/test_startup.py`

**Interfaces:** none new. `render_analytics(manifest, vector_store) -> None` keeps its signature.

The page header ("Analytics" title + subtitle) goes (the tab names it). Both `st.columns` pairs go:
the four charts stack in today's order — Total chunks, Chunks by file type, (latency), Eval runs,
Best-match score per question — each full width, with their titles and empty states.

- [ ] **Step 1: Write the failing test**

```python
def test_analytics_fits_the_left_half(chatting):
    app = _tab(_open(), "Analytics")
    assert any("Index growth" in m.value for m in app.sidebar.markdown)
    assert not app.sidebar.columns                 # charts stack, none side by side
    assert not any('class="memex-title"' in m.value for m in app.sidebar.markdown)
```

- [ ] **Step 2: Run it to see it fail** — `uv run pytest tests/test_startup.py -k analytics -q`
  Expected: FAIL on `app.sidebar.columns`.
- [ ] **Step 3: Implement** the stacked layout.
- [ ] **Step 4: Run the full suite** — Expected: all PASS.
- [ ] **Step 5: Commit** — `git commit -m "Stack the analytics charts for the left half"`

---

### Task 4: Six starter tiles

**Files:**
- Modify: `ui/components.py` — `STARTER_QUESTIONS` (~465) and `render_empty_state` (~472)
- Modify: `ui/styles.py` — tile CSS
- Test: `tests/test_startup.py`

**Interfaces:**
- Produces (exact values, spec "The six tiles"):

```python
STARTER_QUESTIONS: tuple[tuple[str, str], ...] = (
    ("Projects",   "How many projects do I have?"),
    ("Recent",     "What have I been working on lately?"),
    ("File types", "What kinds of files do I have?"),
    ("Count",      "How many PDFs do I have?"),
    ("Find",       "Where is my resume file?"),
    ("Help",       "What can you do?"),
)
```

`render_empty_state` keeps its title ("Ask anything about your files") and subtitle, drops the
"Try asking" label, and draws two `st.columns(3)` rows. Each cell:
`<div class="memex-tile-kind">{kind}</div>` then `st.button(question, key=f"starter_{i}",
use_container_width=True)`; a click sets `pending_query` and reruns, as today. CSS: a column block
that holds `.memex-tile-kind` (`:has()`, as `.memex-open-files` does) is the card (`--card`
surface, `--border` hairline, `--radius-sm`); the kind label is small uppercase `--accent-3`; the
button inside is borderless and transparent, its `::after` stretched over the whole card
(`position:absolute; inset:0` on a `position:relative` card) so the entire tile is clickable;
hover and `:focus-visible` turn the card's border `--accent-3`.

- [ ] **Step 1: Write the failing tests**

```python
from ui.components import STARTER_QUESTIONS

def _tiles(app):
    return [b for b in app.button if (b.key or "").startswith("starter_")]

def test_empty_chat_offers_the_six_tiles(chatting):
    assert [b.label for b in _tiles(_open())] == [q for _, q in STARTER_QUESTIONS]

def test_a_tile_asks_its_question(chatting):
    app = _open()
    app.button(key="starter_0").click().run()
    assert _conversation(app) == ["How many projects do I have?",
                                  "Answer to How many projects do I have?"]

def test_tiles_leave_once_the_chat_starts(chatting):
    app = _open()
    _ask(app, "one")
    assert not _tiles(app)
```

- [ ] **Step 2: Run them to see them fail** — Expected: FAIL (three tiles, old keys).
- [ ] **Step 3: Implement** the tiles and CSS.
- [ ] **Step 4: Run the full suite** (includes `tests/test_styles.py`: no colour literals) —
  Expected: all PASS.
- [ ] **Step 5: Commit** — `git commit -m "Offer six starter tiles in a 2 by 3 grid"`

---

### Task 5: The 50 / 50 split and the tab bar's look

**Files:**
- Modify: `ui/styles.py` — sidebar width, drag handle, tab bar, padding for the wider half

**Interfaces:** consumes the `memex-tabs` marker (Task 2) and the tile classes (Task 4).

CSS to add (values the spec pins; selectors for the handle found in the running app):
- Only from 768 px up, and only while open:
  `section[data-testid="stSidebar"][aria-expanded="true"]` gets `width`, `min-width` and
  `max-width` of `50vw`, each `!important` (Streamlit sets the width inline from
  `localStorage.sidebarWidth`). The collapsed state keeps Streamlit's own rules.
- Hide the sidebar's drag handle (the re-resizable right-edge handle; find its element with
  Playwright) and its double-click reset.
- Tab bar: the radiogroup in the block holding `.memex-tabs` loses its radio circles; options sit
  in a row over a `--border` hairline; the checked one is `--accent-3` text with a 2 px
  `--accent-3` underline; hover darkens the text.
- Sidebar content padding grows to suit a half-window (≈2 rem each side); the main
  `.block-container` padding may drop to 2 rem when the half is narrow.

- [ ] **Step 1: Write the CSS**, then run `uv run pytest tests/test_styles.py -q` — Expected: PASS.

- [ ] **Step 2: Check it in the browser** — start the app on this PC (models and index present):
  `uv run streamlit run ui/app.py --server.port 8599 --server.headless true` (run in background).
  With Playwright at 1280×900 and 1920×1080, in light and in dark (Appearance in Settings):
  - `document.querySelector('[data-testid="stSidebar"]').getBoundingClientRect().width` is
    `innerWidth / 2` (±2 px);
  - the chat input's left edge is right of the sidebar's right edge, and it stays visible after
    asking 6 questions (scroll the chat; the left half doesn't move);
  - no drag handle is visible or draggable on the sidebar's edge;
  - collapsing then re-opening the left half brings it back to half width;
  - the tab bar, tiles (hover + keyboard focus) and filter note read clearly.
  Save screenshots to `.superpowers/` (gitignored) and look at each. Stop the app afterwards and
  delete `.playwright-mcp/`.

- [ ] **Step 3: Run the full suite** — Expected: all PASS.
- [ ] **Step 4: Commit** — `git commit -m "Split the window in half and style the tab bar"`

---

# Part 2 — answers behind the tiles

### Task 6: Recognising the tile questions

**Files:**
- Modify: `agents/router.py` — `QueryIntent`, new `_PROJECTS_RE`, `_RECENT_RE`, `_META_NOUN`,
  `classify_intent`, new `FileType` + `parse_file_type`
- Modify: `storage/schema.sql` — the `intent` column comment lists the new values
- Test: `tests/test_agents.py` (`TestRouter`)

**Interfaces:**
- Produces:
  - `QueryIntent.PROJECTS = "projects"`, `QueryIntent.RECENT = "recent"`.
  - `classify_intent` order: chitchat → meta → projects → recent → content; like today, a pattern
    must match the **whole** normalised message (after `_without_opener`).
  - `_META_NOUN` also accepts `pdfs`, `photos`, `images`, `pictures`.
  - `@dataclass(frozen=True) class FileType: singular: str; plural: str; extensions: frozenset[str]`
  - `parse_file_type(query: str) -> FileType | None` — a dotted extension in the question wins
    (`".csv files"` → `FileType("`.csv` file", "`.csv` files", {".csv"})`); otherwise the first
    word found in this table:

| words | singular / plural | extensions |
|---|---|---|
| pdf, pdfs | PDF file / PDF files | .pdf |
| word, docx | Word document / Word documents | .docx |
| spreadsheet(s), excel, xlsx | spreadsheet / spreadsheets | .xlsx .xlsm .csv |
| csv | CSV file / CSV files | .csv |
| presentation(s), powerpoint, pptx, slides | presentation / presentations | .pptx |
| notebook(s), jupyter, ipynb | notebook / notebooks | .ipynb |
| image(s), photo(s), picture(s) | image / images | every `ParserStrategy.IMAGE` extension |
| python, py | Python file / Python files | .py |
| markdown, md | Markdown file / Markdown files | .md |
| text, txt | text file / text files | .txt |

- [ ] **Step 1: Write the failing tests** (in `TestRouter`)

```python
@pytest.mark.parametrize("q", [
    "How many projects do I have?", "HOW MANY PROJECTS DO I HAVE", "how many projects are there",
    "what projects do I have", "which projects do I have?", "list my projects",
    "show me my projects", "which projects are on this computer?",
    "what projects are on my machine", "which projects live on this machine?",
])
def test_projects_intent(self, q):
    assert classify_intent(q) == QueryIntent.PROJECTS

@pytest.mark.parametrize("q", [
    "What have I been working on lately?", "what have i been working on",
    "what did I work on recently?", "what am I working on?", "show me my recent files",
    "show my latest files", "what files did I change recently?", "recent files",
])
def test_recent_intent(self, q):
    assert classify_intent(q) == QueryIntent.RECENT

@pytest.mark.parametrize("q", [
    "How many PDFs do I have?", "how many photos do I have", "how many pictures do I have",
    "how many images have you indexed?", "how many python files do I have?",
    "how many word documents do I have?", "how many .csv files are there?",
])
def test_counting_a_type_is_meta(self, q):
    assert classify_intent(q) == QueryIntent.META

@pytest.mark.parametrize("q", [
    "what have I been working on in the thesis repo?", "what did I work on for the client?",
    "how many projects does the EU fund?", "which projects use pytorch?", "list my project ideas",
    "how many images do I need for training?", "how many PDFs did the client send?",
])
def test_look_alikes_stay_content(self, q):
    assert classify_intent(q) == QueryIntent.CONTENT

@pytest.mark.parametrize("q, plural, exts", [
    ("How many PDFs do I have?", "PDF files", {".pdf"}),
    ("how many word documents do I have?", "Word documents", {".docx"}),
    ("how many spreadsheets do I have?", "spreadsheets", {".xlsx", ".xlsm", ".csv"}),
    ("how many .csv files are there?", "`.csv` files", {".csv"}),
    ("how many python files do I have?", "Python files", {".py"}),
])
def test_file_type_asked_for(self, q, plural, exts):
    t = parse_file_type(q)
    assert t.plural == plural and t.extensions == exts

def test_photos_are_images(self):
    assert ".jpg" in parse_file_type("how many photos do I have").extensions

def test_no_file_type_for_all_files(self):
    assert parse_file_type("how many files do you have?") is None

def test_every_tile_reaches_its_answer(self):
    from ui.components import STARTER_QUESTIONS
    intents = [classify_intent(q) for _, q in STARTER_QUESTIONS]
    assert intents == [QueryIntent.PROJECTS, QueryIntent.RECENT, QueryIntent.META,
                       QueryIntent.META, QueryIntent.CONTENT, QueryIntent.CHITCHAT]
    assert parse_file_request(STARTER_QUESTIONS[4][1]).explicit
```

- [ ] **Step 2: Run them to see them fail** — `uv run pytest tests/test_agents.py -k Router -q`
  Expected: FAIL (`AttributeError: PROJECTS`).
- [ ] **Step 3: Implement** the intents, patterns, nouns and `parse_file_type`.
- [ ] **Step 4: Run the full suite** — every existing router case must still pass. Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "Recognise questions about projects, recent work and file types"`

---

### Task 7: Finding projects

**Files:**
- Create: `agents/projects.py`
- Modify: `ingestion/watcher.py` — add `watched_roots()`
- Create: `tests/test_projects.py`; Modify: `tests/test_watcher.py`

**Interfaces:**
- Produces:

```python
PROJECT_FILES: dict[str, str] = {        # lower-case file name -> kind, in display order
    "pyproject.toml": "Python", "setup.py": "Python", "requirements.txt": "Python",
    "environment.yml": "Conda", "package.json": "Node", "cargo.toml": "Rust",
    "pom.xml": "Java", "cmakelists.txt": "C/C++",
}

@dataclass(frozen=True)
class Project:
    folder: Path
    kinds: tuple[str, ...]     # the project folder's own markers, deduped, "git" last
    files: tuple[str, ...]     # every indexed path inside the folder

def has_git(folder: Path) -> bool                   # (folder / ".git").exists()
def find_projects(paths: Iterable[str], roots: Iterable[str | Path],
                  has_git: Callable[[Path], bool] = has_git) -> list[Project]
def project_of(path: str, projects: Sequence[Project]) -> Project | None
```

  and in `ingestion/watcher.py`: `watched_roots() -> list[Path]` =
  `[Path(d) for d in _watch_dirs(_load_config())]`.

The rule (spec, "New answer: projects"): candidates are folders **strictly inside a root** that hold
an indexed `PROJECT_FILES` name, or hold a `.git` (checked only on ancestors of indexed files,
strictly inside a root). Roots themselves and anything above them are never candidates; with no
roots, use `[Path.home()]`. Keep a candidate only if no kept candidate is its ancestor (walk them
shallowest first). Sorted by folder.

- [ ] **Step 1: Write the failing tests** in `tests/test_projects.py`

```python
def _projects(paths, roots=("/home",), git=()):
    gits = {Path(f"/home/{g}") for g in git}
    return find_projects([str(Path(f"/home/{p}")) for p in paths], roots, lambda d: d in gits)

def test_a_project_file_makes_a_project():
    [p] = _projects(["code/memex/pyproject.toml", "code/memex/app.py"])
    assert p.folder == Path("/home/code/memex") and p.kinds == ("Python",)
    assert {Path(f) for f in p.files} == {Path("/home/code/memex/pyproject.toml"),
                                          Path("/home/code/memex/app.py")}

def test_git_alone_makes_a_project():
    [p] = _projects(["site/index.html"], git=["site"])
    assert p.kinds == ("git",)

def test_kinds_are_deduped_with_git_last():
    [p] = _projects(["m/requirements.txt", "m/setup.py", "m/package.json"], git=["m"])
    assert p.kinds == ("Python", "Node", "git")

def test_a_readme_alone_is_not_a_project():
    assert _projects(["notes/README.md", "notes/a.md"]) == []

def test_nested_projects_belong_to_the_outer_one():
    ps = _projects(["memex/pyproject.toml", "memex/docs/diagrams/package.json"])
    assert [p.folder for p in ps] == [Path("/home/memex")] and ps[0].kinds == ("Python",)

def test_a_watched_root_is_never_a_project():
    ps = _projects(["package.json", "memex/pyproject.toml", "site/x.html"], git=["", "site"])
    assert {p.folder.name for p in ps} == {"memex", "site"}

def test_nothing_above_a_root_is_checked_for_git():
    checked = []
    find_projects([str(Path("/home/a/b.txt"))], ["/home"], lambda d: checked.append(d) or False)
    assert checked and all(d != Path("/home") and d.is_relative_to(Path("/home")) for d in checked)

def test_project_of():
    ps = _projects(["memex/pyproject.toml", "loose/x.md"])
    assert project_of(str(Path("/home/memex/ui/app.py")), ps).folder.name == "memex"
    assert project_of(str(Path("/home/loose/x.md")), ps) is None

def test_thousands_of_files_take_well_under_a_second():
    paths = [str(Path(f"/home/p{i % 500}/sub/f{i}.py")) for i in range(5000)]
    started = time.perf_counter()
    find_projects(paths, ["/home"], lambda d: False)
    assert time.perf_counter() - started < 0.5
```

  In `tests/test_watcher.py`: `watched_roots()` with `_load_config` monkeypatched to
  `{"watch": {"directories": ["~/Docs", None]}}` returns `[Path.home() / "Docs"]`.

- [ ] **Step 2: Run them to see them fail** — Expected: `ModuleNotFoundError: agents.projects`.
- [ ] **Step 3: Implement** `agents/projects.py` and `watched_roots`.
- [ ] **Step 4: Run the full suite** — Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "Find project folders in the index"`

---

### Task 8: The projects and recent-work answers

**Files:**
- Create: `agents/overview.py`
- Create: `tests/test_overview.py`

**Interfaces:**
- Consumes: `find_projects`, `project_of`, `has_git` (Task 7); `passes_filters`,
  `RetrievalFilters` (`agents/query_agent.py`); `Manifest.all_indexed_paths()`.
- Produces:

```python
RECENT_DAYS = 14
RECENT_FALLBACK = 10
MAX_PROJECTS_LISTED = 20
MAX_RECENT_GROUPS = 8

def ago(ts: float, now: float) -> str
def file_mtime(path: str) -> float | None          # os.stat; None when missing
def short_folder(path: str | Path) -> str          # last two parts after the drive/root, "/"-joined:
                                                   # "/home/notes" -> "home/notes", "/d" -> "d"

class OverviewResponder:
    def __init__(self, manifest: Manifest, roots: Sequence[str | Path] | None = None, *,
                 now: Callable[[], float] = time.time,
                 mtime: Callable[[str], float | None] = file_mtime,
                 has_git: Callable[[Path], bool] = has_git): ...
    def projects(self, filters: RetrievalFilters | None = None) -> SummarizerResponse
    def recent(self, filters: RetrievalFilters | None = None) -> SummarizerResponse
```

`roots=None` means `ingestion.watcher.watched_roots()`, imported inside the method at answer time.
Projects are found from every indexed path (a deleted marker file still names its project), but a
file whose `mtime(path) is None` is skipped for times, recent work and file listings. A project is
shown if any of its files passes the filters; its "changed" time is the newest known mtime of
those files.

`ago`: < 1 day (or in the future) → `today`; < 2 days → `yesterday`; < 14 days → `N days ago`;
< 60 days → `N weeks ago` (days // 7); < 365 days → `N months ago` (days // 30); else
`N years ago` (days // 365).

Exact copy (`{s}` = "s" unless the number is 1):
- Projects: `You have **{n} project{s}** on this computer:` then, newest change first, one line
  each: ``- **{folder.name}** in `{folder.parent}` · {" · ".join(kinds)} · changed {ago}``
  (drop ` · changed …` when no time is known); beyond 20: `…and {n - 20} more.`
  None: ``I didn't find any projects. A project is a folder with a git repository or a project
  file such as `pyproject.toml` or `package.json`.``
  `sources` = the listed folder names; `files` = the listed folders as `str`.
- Recent: `In the last 14 days you changed **{n} file{s}** in {g} place{s}:` then per group,
  newest first: ``- **{label}** · {count} file{s}: `{name}` ({ago}), …`` (the group's 3 newest;
  label = project folder name, else `short_folder` of the parent); beyond 8 groups:
  `…and {k} more places.` Fallback: `Nothing changed in the last 14 days. These are the files you
  changed most recently:` then up to 10 lines ``- `{name}` in `{parent}` · {ago}``.
  Empty index: `I haven't indexed any files yet.` Files indexed but none readable on disk:
  `I couldn't find any of your indexed files on disk.` `files` = up to the 10 newest files listed.
- Both, when `filters.active`, end with a line
  `_Only files in the current filter ({filters.describe()}) are counted._`

- [ ] **Step 1: Write the failing tests** in `tests/test_overview.py`

```python
NOW, DAY = datetime(2026, 12, 22, 12).timestamp(), 86400

@pytest.fixture
def make(tmp_path):
    def _make(files: dict[str, float | None], git=()):
        m = Manifest(db_path=tmp_path / "m.db"); m.init()
        for p in files:
            m.upsert_file(str(Path(f"/home/{p}")), "h", 1, Path(p).suffix, 1)
        times = {str(Path(f"/home/{p}")): None if d is None else NOW - d * DAY
                 for p, d in files.items()}
        gits = {Path(f"/home/{g}") for g in git}
        return OverviewResponder(m, ["/home"], now=lambda: NOW,
                                 mtime=lambda p: times[str(Path(p))], has_git=lambda d: d in gits)
    return _make

@pytest.mark.parametrize("days, text", [(0, "today"), (0.5, "today"), (-1, "today"),
    (1, "yesterday"), (3, "3 days ago"), (20, "2 weeks ago"), (90, "3 months ago"),
    (800, "2 years ago")])
def test_ago(days, text):
    assert ago(NOW - days * DAY, NOW) == text

def test_projects_newest_first(make):
    r = make({"old/pyproject.toml": 40, "new/package.json": 2}).projects()
    assert "You have **2 projects** on this computer:" in r.text
    assert r.text.index("**new**") < r.text.index("**old**")
    assert "Node · changed 2 days ago" in r.text
    assert r.files == [str(Path("/home/new")), str(Path("/home/old"))]

def test_one_project_is_singular(make):
    assert "**1 project**" in make({"a/setup.py": 1}).projects().text

def test_long_lists_are_cut_at_twenty(make):
    r = make({f"p{i}/setup.py": i for i in range(25)}).projects()
    assert r.text.count("\n- ") == 20 and "…and 5 more." in r.text

def test_no_projects_says_what_counts(make):
    assert "I didn't find any projects" in make({"notes/a.md": 1}).projects().text

def test_projects_respect_filters(make):
    r = make({"a/setup.py": 1, "a/x.pdf": 1, "b/setup.py": 1}).projects(
        RetrievalFilters(extensions=(".pdf",)))
    assert "**1 project**" in r.text and "**a**" in r.text
    assert "Only files in the current filter (.pdf) are counted." in r.text

def test_deleted_files_are_skipped(make):
    r = make({"a/setup.py": None, "a/main.py": 3}).projects()
    assert "changed 3 days ago" in r.text

def test_recent_groups_by_project_and_folder(make):
    r = make({"memex/setup.py": 30, "memex/app.py": 2, "notes/today.md": 0,
              "notes/old.md": 40}).recent()
    assert "you changed **2 files** in 2 places" in r.text
    assert "**memex** · 1 file: `app.py` (2 days ago)" in r.text
    assert "**home/notes**" in r.text and "old.md" not in r.text

def test_recent_falls_back_to_the_newest_files(make):
    r = make({f"n/f{i}.md": 20 + i for i in range(12)}).recent()
    assert r.text.startswith("Nothing changed in the last 14 days.")
    assert r.text.count("\n- ") == 10 and "f0.md" in r.text and "f11.md" not in r.text

def test_recent_on_an_empty_index(make):
    assert make({}).recent().text == "I haven't indexed any files yet."

def test_recent_when_every_file_is_gone(make):
    assert make({"a/x.md": None}).recent().text == \
        "I couldn't find any of your indexed files on disk."

def test_three_thousand_files_well_under_a_second(make):
    responder = make({f"p{i % 300}/f{i}.py": i % 30 for i in range(3000)})
    started = time.perf_counter()
    responder.projects(); responder.recent()
    assert time.perf_counter() - started < 1.0
```

- [ ] **Step 2: Run them to see them fail** — Expected: `ModuleNotFoundError: agents.overview`.
- [ ] **Step 3: Implement** `agents/overview.py`.
- [ ] **Step 4: Run the full suite** — Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "Answer how many projects there are and what changed lately"`

---

### Task 9: Counting one file type

**Files:**
- Modify: `agents/router.py` — `MetaResponder.answer(query: str, filters: RetrievalFilters | None = None)`
- Test: `tests/test_agents.py` (`TestRouter`)

**Interfaces:**
- Consumes: `parse_file_type`, `FileType` (Task 6); `short_folder` (Task 8);
  `Manifest.all_indexed_paths()` (includes files with no text); `passes_filters`.
- Produces: the new `filters` parameter (Task 11 passes it).

When `parse_file_type(query)` is not None (and the index isn't empty), the answer is:
`You have **{n:,}** {plural}.` (`**1** {singular}` for one), then — counting the parent folders of
the matching files — 1 folder: ``All of them are in `{a}`.`` (``It's in `{a}`.`` for one file);
otherwise ``Most are in `{a}` ({n}), `{b}` ({n}) and `{c}` ({n}).`` (top 3, joined naturally when
fewer). Zero: `You have no {plural} in the index.` With active filters, the same
`_Only files in the current filter (…) are counted._` line as Task 8. Otherwise today's answer,
unchanged.

- [ ] **Step 1: Write the failing tests**

```python
def _meta(tmp_path, files):
    m = Manifest(db_path=tmp_path / "m.db"); m.init()
    for path, chunks in files:
        m.upsert_file(str(Path(path)), "h", 1, Path(path).suffix, chunks)
    return MetaResponder(m, MagicMock(spec=VectorStore))

def test_counts_the_type_asked_for(self, tmp_path):
    r = _meta(tmp_path, [("/d/a.pdf", 1), ("/d/b.pdf", 2), ("/d/c.md", 1)]).answer(
        "How many PDFs do I have?")
    assert r.text == "You have **2** PDF files. All of them are in `d`."

def test_photos_without_text_are_counted(self, tmp_path):
    r = _meta(tmp_path, [("/p/a.jpg", 0), ("/p/b.png", 0)]).answer("how many photos do I have")
    assert "**2** images" in r.text

def test_most_common_folders_are_named(self, tmp_path):
    files = [(f"/x/{i}.pdf", 1) for i in range(3)] + [(f"/y/{i}.pdf", 1) for i in range(2)] \
          + [("/z/0.pdf", 1), ("/w/0.pdf", 1)]
    r = _meta(tmp_path, files).answer("how many pdfs do I have?")
    assert "Most are in `x` (3), `y` (2)" in r.text

def test_none_of_that_type(self, tmp_path):
    r = _meta(tmp_path, [("/d/a.md", 1)]).answer("how many PDFs do I have?")
    assert r.text == "You have no PDF files in the index."

def test_type_count_respects_filters(self, tmp_path):
    r = _meta(tmp_path, [("/d/a.pdf", 1), ("/e/b.pdf", 1)]).answer(
        "how many PDFs do I have?", RetrievalFilters(folders=(str(Path("/d")),)))
    assert "**1** PDF file" in r.text and "Only files in the current filter" in r.text
```

- [ ] **Step 2: Run them to see them fail** — Expected: FAIL (generic answer returned).
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the full suite** — Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "Count the file type a question asks about"`

---

### Task 10: The Find and Help tiles, and opening a project's folder

**Files:**
- Modify: `agents/file_finder.py` — résumé ↔ CV
- Modify: `agents/router.py` — `ChitchatResponder._CAPABILITY_REPLY`
- Modify: `utils/open_file.py` — `open_file` opens a folder
- Test: `tests/test_file_finder.py`, `tests/test_agents.py`, `tests/test_open_file.py`

**Interfaces:**
- Produces: `open_file(path)` — a directory is launched (Explorer / `xdg-open`) and returns `True`.
- File finder: before taking terms, "curriculum vitae" → "cv"; a term `resume` also matches name
  words `cv`, and `cv` also matches `resume` (accents are already folded).

New help reply (exact copy):

```
I'm **Memex**. I've read the files in the folders you chose, and I answer questions from what's actually in them, citing the files I used.

Things to try:
- "How many projects do I have?" or "What have I been working on lately?"
- "Summarise my notes on <a topic>" or "What did I write about <a topic>?"
- "Compare <one thing> and <another>"
- "Where is my resume file?" finds a file by its name; click it to open it.
- "What kinds of files do I have?" or "How many PDFs do I have?" tell you what's indexed.

Every answer lists its sources underneath, and each one opens with a click.
```

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_file_finder.py
def test_resume_finds_a_cv(make_finder):
    finder = make_finder("docs/Palak_CV.pdf", "docs/notes.md")
    assert _found(finder, "Where is my resume file?") == ["docs/Palak_CV.pdf"]

def test_cv_finds_a_resume(make_finder):
    assert _found(make_finder("docs/Résumé 2025.pdf"), "where is my cv?") == ["docs/Résumé 2025.pdf"]

def test_curriculum_vitae_finds_a_cv(make_finder):
    assert _found(make_finder("cv.docx"), "where is my curriculum vitae file") == ["cv.docx"]

def test_no_resume_is_said_plainly(make_finder):
    assert "No file name matches “resume”" in make_finder("a.md").not_found_note(
        "Where is my resume file?")

# tests/test_agents.py (TestRouter)
def test_replies_name_no_ones_projects(self):
    for reply in (ChitchatResponder._CAPABILITY_REPLY, ChitchatResponder._GREETING_REPLY,
                  ChitchatResponder._THANKS_REPLY):
        assert "FrameSmith" not in reply and "ArxivLens" not in reply

# tests/test_open_file.py
def test_a_folder_opens(launched, tmp_path):
    assert open_file(str(tmp_path)) is True
    assert launched == [("open", tmp_path)]
```

- [ ] **Step 2: Run them to see them fail** — Expected: FAIL.
- [ ] **Step 3: Implement** the alias, the reply and folder opening.
- [ ] **Step 4: Run the full suite** — Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "Find a CV as a resume, open project folders, generic help"`

---

### Task 11: Wiring the new answers into Memex

**Files:**
- Modify: `agents/graph.py` — `__init__`, `stream`, `run` path (`_select_branch`,
  new `_overview_node`, `_meta_node` passes filters)
- Test: `tests/test_agents.py` (`TestMemexGraph` fixture + tests), `tests/test_startup.py`

**Interfaces:**
- Consumes: `OverviewResponder` (Task 8), `MetaResponder.answer(query, filters)` (Task 9),
  `QueryIntent.PROJECTS / RECENT` (Task 6).
- Produces: `MemexGraph._overview: OverviewResponder | None` (None without a manifest; then those
  intents fall back to search, as meta does). `last_intent` is `"projects"` / `"recent"` for them;
  `last_sources` / `last_files` come from the response; nothing is streamed from the LLM.

- [ ] **Step 1: Write the failing tests.** In the `TestMemexGraph.graph` fixture add
  `manifest.upsert_file(str(Path("/code/app/pyproject.toml")), "h", 1, ".toml", 1)` and
  `graph._overview = OverviewResponder(manifest, ["/"], has_git=lambda d: False)`.

```python
def test_graph_stream_projects(self, graph):
    text = "".join(graph.stream("How many projects do I have?"))
    assert "**1 project**" in text
    assert graph.last_intent == "projects" and graph.last_files == [str(Path("/code/app"))]
    graph._summarizer.answer_stream.assert_not_called()

def test_graph_stream_recent(self, graph):
    "".join(graph.stream("what have I been working on lately?"))
    assert graph.last_intent == "recent"
    graph._summarizer.answer_stream.assert_not_called()

def test_graph_run_projects(self, graph):
    assert "project" in graph.run("list my projects").text
    graph._summarizer.answer.assert_not_called()

def test_graph_stream_counts_a_type(self, graph):
    assert "**1** image" in "".join(graph.stream("how many images do I have?"))
```

  In `tests/test_startup.py`, add `("projects", False)` to the parametrisation of
  `test_answer_shows_its_files_and_credits_the_model_only_if_used`.

- [ ] **Step 2: Run them to see them fail** — Expected: FAIL (content path taken).
- [ ] **Step 3: Implement** the wiring.
- [ ] **Step 4: Run the full suite** — Expected: PASS (including
  `test_questions_are_never_written_to_the_log`).
- [ ] **Step 5: Commit** — `git commit -m "Answer the tile questions from the index"`

---

### Task 12: Docs, screenshots and the final check

**Files:**
- Modify: `README.md`; `docs/diagrams/03-answering.mmd` → `images/diagrams/03-answering.svg`;
  `images/screenshot-chat.png`, `images/screenshot-analytics.png`

- [ ] **Step 1: README.** Main features: the split screen and the starter tiles; a "Questions
  about all your files" feature (projects, recent work, counts by type — instant, no AI). Using
  Memex: a new first subsection on the layout (left half tabs, opens on Settings, collapse arrow);
  "Asking questions" mentions the tiles; "Search filters" are in the Chats tab and keep applying,
  with the note above the chat; "Appearance" is in the Settings tab; "Analytics" is a tab in the
  left half. Known limitations: replace "List my PDFs returns totals…" with "Counting a file type
  gives the number and the main folders, not the full list." Update the test count in the header
  line and in "Tests". Add both features to "Completed milestones".
- [ ] **Step 2: Diagram.** In `03-answering.mmd`, the Route step also names "projects, recent work
  and counts: answered from the index, no AI". Render: `cd docs/diagrams && npm run render`.
  Expected: `images/diagrams/03-answering.svg` updated; check it renders.
- [ ] **Step 3: Screenshots** (app running as in Task 5, light mode, 1280×900): the split screen
  with an answered question and its sources → `images/screenshot-chat.png`; the Analytics tab open
  beside a chat → `images/screenshot-analytics.png`. Look at both. Stop the app; delete
  `.playwright-mcp/`.
- [ ] **Step 4: Final check.** Full suite — Expected: all PASS, count noted in the README. In the
  running app, click all six tiles once on the real index and read each answer: every one correct.
- [ ] **Step 5: Commit** — `git commit -m "Document the split screen and the starter questions"`
