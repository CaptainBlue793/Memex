# Split screen and starter questions that always answer well

**Status:** design · 2026-12-22 · branch `feature/split-screen` (to be created)

## Intent

Two changes, built in this order on one branch and merged together:

1. **Part 1 — the split screen.** The window is split into two equal halves. The **left half** holds
   everything around the chat, behind three tabs: **Chats · Analytics · Settings**. Clicking a tab
   swaps what the left half shows. The **right half** is the chat, always visible. On an empty chat
   the right half shows **six starter questions** as a grid of tiles, 2 rows × 3 columns.
2. **Part 2 — answers behind the tiles.** The six tiles are the generic questions people ask first
   when they test a system like this ("How many projects do I have?"). Today most of those are
   answered badly, because a normal answer reads only ~8 passages: it can't count across the
   whole index and has no sense of "lately". Part 2 gives each of them a correct, instant answer.

**Why:** the user wants analytics and settings one click away beside the chat, rather than a
narrow sidebar and a Chat/Analytics switch that hides the chat. The tiles are the first thing a
new user clicks; a confidently wrong answer there ("You have 3 projects" when there are 9) makes
the whole app look broken, so every tile must answer correctly.

The approved mockup is card **B** in
`.superpowers/brainstorm/380-1797939876/content/layout.html` (the tabs in it are clickable). The
tile *wording* in that mockup is a placeholder; the final six are in Part 2 below.

## What the user decided

- Left half and right half are **equal** (50 / 50).
- Left half: **three tabs, Chats · Analytics · Settings** (mockup card B), in that order.
- The left half **starts on Settings**.
- Analytics lives **only in the left half**, opened by its tab.
- Six starter questions in a **2 × 3 grid** in the chat half.
- The six are **fixed, generic** questions of the "first test" kind, the same for everyone (not
  filled in from the user's files, not written by the AI).
- Memex is **taught to answer them properly** (option A), rather than limiting the tiles to
  questions that already work.
- Build the split by **widening Streamlit's own sidebar** to half the window (see Approaches).

## Goals

- A 50 / 50 split at common desktop widths (1280–2560 px), in light and dark mode.
- The left half and the chat scroll **independently**; the "Ask anything" box stays pinned at the
  bottom of the right half however long the chat or the left tab gets.
- Tabs switch the left half instantly, without touching the chat or its in-progress state.
- The six tiles each produce a **correct** answer on any user's machine, in about a second or
  less, with **no AI call and no graphics card use**.
- The new answers also work when the question is **typed**, in its common phrasings — not only
  when it comes from a tile.

## Non-goals

- No change to how content questions are searched, re-ranked or answered.
- No new analytics measurements; the Analytics tab shows today's charts, laid out for the half.
- No change to the model setup page or the "Ready to index" page (they have no sidebar).
- No Streamlit upgrade (stays `streamlit==1.36.0`) and no move away from Streamlit.
- No follow-ups on the new answers ("and which of those use Python?") — those go to normal search
  as today.
- No mobile layout work beyond what Streamlit already does on narrow windows.

## Anti-goals (failure even if it "works")

- A tile that gives a wrong count or a wrong list.
- The chat box scrolling out of view, or the left half scrolling away with the chat.
- Search filters silently narrowing the chat while their controls are hidden on another tab.
- Any personal name (FrameSmith, ArxivLens, the developer's folders) in text other users see.
- Hard-coded colours: everything comes from `utils/palette.py`, so dark mode keeps working.

## Constraints found in the code

- **Streamlit 1.36's sidebar is a resizable panel.** Its width is set inline from a value saved
  in the browser's `localStorage` (`sidebarWidth`), with a minimum of 244 px and a maximum of
  `min(550px, 90% of the window)`, and it has a drag handle on its right edge. Making it exactly
  half the window needs CSS that overrides `width`, `min-width` and `max-width` with
  `!important`, and the drag handle must be hidden so it can't fight that.
- Below Streamlit's medium breakpoint the sidebar collapses into an overlay. That stays as is.
- **`st.chat_input` is pinned to the bottom only when called at the top level of the main
  area**; inside columns or containers it is drawn inline. With the sidebar approach the chat stays
  in the main area, so it stays pinned.
- **`st.tabs` can't start on a tab other than the first**, can't be switched from code, and
  draws every tab's contents on every run (Analytics charts would be computed while hidden).
- Streamlit drops a widget's state on any run where it isn't drawn. `_init_session` already
  re-assigns the search filter keys each run for this reason; the same applies when the Chats
  tab is hidden.
- The manifest stores **no file modified time** (`files.indexed_at` / `updated_at` are index
  times, and are all the same after a first index). The file's real modified time must be read
  from disk, as `passes_filters` already does.
- Project marker files `.toml`, `.json`, `.txt`, `.xml`, `.md` are indexed; `.git` folders and
  extension-less files are not, so `.git` must be checked on disk.
- `Manifest.distinct_extensions()` skips files with no text (`chunk_count > 0`); counting photos
  must include them.
- Everything stays local; no new dependencies.

## Approaches

**Building the split** (decided: the first)

| | How | Trade-off |
|---|---|---|
| **Widen the sidebar** ✔ | Keep `st.sidebar`, force it to 50 % with CSS, put the tabs in it. | Independent scrolling and the pinned chat box come for free; existing sidebar code keeps working. Depends on overriding Streamlit's sidebar CSS, which the app already does heavily. |
| Two columns | `st.columns(2)`, each half an `st.container(height=…)`. | More rework; `height` is a fixed pixel number, so halves don't fit the window as it is resized; the chat box goes inline. |

**The tabs** (builder-level, chosen): a horizontal radio styled as a tab bar, like today's
Chat/Analytics switch, rather than `st.tabs` — it can start on Settings and only draws the open
tab.

**Where the six questions come from** (decided: fixed generic questions, made to work)

| | Trade-off |
|---|---|
| Fixed, generic, and teach Memex to answer them ✔ | Every tile right; the same answers work when typed. Real new work (Part 2). |
| Fixed, generic, only ones that already work | UI-only, but "How many projects do I have?" would be out and the tiles bland. |
| Filled in from the user's files | Always answerable, but shows real file names on the start screen; the user wanted generic. |
| Written by the AI after each index run | Most natural wording, but costs GPU time, changes each time, occasionally half-answerable. |

---

## Part 1 — the split screen

### Layout

```
┌──────────────── left half (sidebar) ───────────────┬──────────── right half (chat) ────────────┐
│ 🧠 Memex                                            │                                           │
│ YOUR MACHINE KNOWS YOU                              │        Ask anything about your files      │
│  Chats   Analytics   [Settings]                     │   Answers come from your own documents…   │
│ ─────────────────────────────────                   │  ┌──────────┐┌──────────┐┌──────────┐     │
│  (contents of the open tab, scrolls on its own)     │  │PROJECTS  ││RECENT    ││FILE TYPES│     │
│                                                     │  └──────────┘└──────────┘└──────────┘     │
│                                                     │  ┌──────────┐┌──────────┐┌──────────┐     │
│                                                     │  │COUNT     ││FIND      ││HELP      │     │
│                                                     │  └──────────┘└──────────┘└──────────┘     │
│ 100% local · no cloud · no telemetry                │  [ Ask anything about your files…    ➤ ] │
└─────────────────────────────────────────────────────┴───────────────────────────────────────────┘
```

- The left half is Streamlit's sidebar at **50 % of the window width**, drag handle hidden.
  Streamlit's collapse arrow stays, so the chat can still be given the full width (my call).
- Top of the left half, above the tabs: the logo and tagline, as today.
- **Tab bar: Chats · Analytics · Settings.** Every new session (a refresh or a restart) opens on
  **Settings**; within a session the chosen tab is remembered while the user chats, switches
  chats or changes models.
- The right half's big "Memex" page header is removed: the logo is already top-left, and the
  empty state has its own title (my call).

### Chats tab

- **＋ New chat**, the 5 most recent chats, and **Older chats (n)** in an expander — as today.
- **✕ Delete this chat** (with its confirmation popover), shown when a saved chat is open.
- **Search filters**: file type, folder, modified — as today, with the "Filtering · …" note.

### Analytics tab

Today's Analytics page, drawn into the left half. The charts that sit side by side today
(index growth beside chunks by file type; retrieval quality beside top score) **stack**, each
the full width of the half, in today's order. Nothing measured changes. Charts are only
computed while this tab is open.

### Settings tab

In this order: **Models** (LLM, embedding, ⚙ Change models) · **Index** (files, chunks, last run
status, and the live progress bar while indexing) · **Actions** (↺ Re-index files, ◎ Health
check) · **Appearance** (System · Light · Dark). The "100% local" / "Claude API" footer stays at
the bottom of the left half under every tab.

### Right half — the chat

- Messages, sources and the pinned **Ask anything** box, as today, at half width.
- **Empty chat:** title, subtitle and the **six tiles** in 2 rows × 3 columns. Each tile shows a
  small uppercase kind label above the question (as in the mockup), and the whole tile is
  clickable; clicking asks the question exactly as if it were typed (today's `pending_query`
  mechanism). Tiles show only on an empty chat, as the three starter buttons do today.
- **Active filters stay visible:** when search filters are on, a one-line "Filtering · …" note
  sits above the chat box, because the Chats tab may be closed (my call). Filters apply to the
  chat whichever tab is open.
- The indexing banner's text changes from "Progress is in the sidebar" to "Progress is in
  Settings".

### Look

All new styling (tab bar, tiles, filter note) uses palette tokens from `utils/palette.py` and is
checked in both light and dark mode. The tiles follow the mockup: card surface, hairline border,
accent-coloured kind label, accent border on hover and keyboard focus.

---

## Part 2 — answers behind the tiles

### The six tiles

In grid order (row 1, then row 2):

| Kind label | Question on the tile | Answered by |
|---|---|---|
| Projects | How many projects do I have? | **new** project answer |
| Recent | What have I been working on lately? | **new** recent-work answer |
| File types | What kinds of files do I have? | today's index answer (meta) |
| Count | How many PDFs do I have? | index answer, **now counting the type asked for** |
| Find | Where is my resume file? | today's file finder, **with résumé ↔ CV** |
| Help | What can you do? | today's help reply, **made generic** |

"Where is my resume file?" says *file* on purpose: that makes the finder say clearly when no
file name matches ("No file name matches “resume”, so I looked inside your files instead")
instead of silently searching.

### New answer: projects

- **What counts as a project** (my call): a folder that contains a `.git` folder (checked on
  disk) or a project file: `pyproject.toml`, `setup.py`, `requirements.txt`, `package.json`,
  `Cargo.toml`, `pom.xml`, `CMakeLists.txt`, `environment.yml`. A README alone does not count
  (it would count docs folders and unpacked downloads).
- **Nested folders belong to the outer project:** a marker inside a folder that is already a
  project (e.g. `Memex/docs/diagrams/package.json`) does not make a second project.
- **A watched root folder (e.g. the home folder) is never a project**, even if it holds a stray
  `package.json`; otherwise the whole profile would count as one project.
- Only folders that contain indexed files are considered, so excluded folders
  (`node_modules`, `.venv`, `AppData` …) never appear.
- **Answer:** "You have **N projects** on this computer:" then one line per project — name,
  folder, a short tag of what it is (Python, Node, git …) and when anything in it last changed —
  most recently changed first. Up to 20 are listed, then "and N more". Each project has a source
  chip; clicking it opens the project's folder.
- None found: say so, and say what counts as a project.

### New answer: recent work

- "Lately" = **files modified in the last 14 days**, using each file's modified time on disk
  (my call).
- Grouped by project (using the project rule above), else by folder; groups with the most
  recent change first; per group the count and the few newest file names with how long ago.
- If nothing changed in 14 days, say so and list the 10 most recently changed files instead.
- Source chips for the files listed, clickable as today.

### Counting a type

"How many PDFs do I have?" and its kin answer the type asked for: "You have **142 PDF files**",
plus where most of them are (the top 3 folders with counts). Types understood: PDFs, Word
documents, spreadsheets / Excel, presentations / slides / PowerPoint, notebooks, images / photos /
pictures, Python files, Markdown files, text files, and an extension written out (".csv files").
Photos and other files with no text are counted. A question about all files keeps today's
answer.

### Find: résumé and CV

The file finder treats **resume, résumé, cv and curriculum vitae** as the same name, so "Where is
my resume file?" finds `Palak_CV.pdf`.

### Help reply

The "What can you do?" reply drops the developer's project names (FrameSmith, ArxivLens) and
uses generic examples, including the kinds of question on the tiles.

### Recognising the questions

Like today's router, a question is only sent to a new answer when the **whole message** is that
kind of question; anything with words left over goes to normal search ("what did my projects'
READMEs say about deadlines" is a content question). Each answer must recognise its common
phrasings, for example:

- Projects: "how many projects do I have", "what/which projects do I have", "list/show (me) my
  projects", "which projects are on this computer/machine/PC".
- Recent: "what have I been working on (lately/recently/this week)", "what did I work on
  recently", "what am I working on", "show (me) my recent/latest files", "what files did I change
  recently".
- Count: "how many <type> do I have / have you indexed", "how many <type> are there".

### Behaviour shared by the new answers

- **Instant:** no AI call, no graphics card; target under one second on a ~3,000-file index
  (the on-disk checks — `.git`, modified times — are the cost to watch).
- **Respect the search filters,** like the file finder, and say so in the answer when filters
  narrowed it.
- **During the first index** they cover the files indexed so far, like every other answer; the
  existing indexing banner already says so.
- **Logged for Analytics** under their own intents (e.g. `projects`, `recent`), timings only, as
  today. The latency chart already shows content answers only, so it is unaffected.
- Answered through the same path as meta answers (whole text at once, then source chips).

---

## Testing

- All existing tests stay green (922 at the time of writing).
- New tests: the phrasings above route to the new answers, and look-alike content questions do
  not; project detection (marker files, `.git` on disk, nested projects, a marker in the home
  folder, excluded folders); recent work (14-day window, the fallback, grouping); counting by
  type (including files with no text, unknown types); résumé ↔ CV; the help reply contains no
  personal names; the left half starts on Settings; filters still apply while the Chats tab is
  closed.
- A visual check in the browser in light and dark mode at 1280 px and 1920 px, with screenshots:
  empty chat with tiles, a long chat (box stays pinned, halves scroll independently), each tab,
  and indexing in progress.

## Docs

- README: the layout and tabs, the starter questions, the new answers; "Known limitations"
  updated ("List my PDFs returns totals" becomes a count of that type); new screenshots.
- `docs/diagrams/03-answering.mmd` gains the new routes (rendered with `render.mjs`).

## Left to the builder

- The exact CSS that forces the 50 % width and hides the drag handle.
- How the tiles are made clickable with a two-line look (styled buttons or otherwise).
- Where project detection lives and how it caches between questions.
- The exact patterns for recognising the questions, and the wording of the answers.
- How a source chip opens a folder rather than a file.

## Calls made in this design (for the user to check)

1. The left half keeps Streamlit's collapse arrow; it can't be drag-resized.
2. The big "Memex" header above the chat is removed.
3. Each new session starts on Settings; within a session the open tab is remembered.
4. Filters keep applying while another tab is open, and the chat shows a "Filtering · …" line.
5. A project is a folder with `.git` or a project file; README alone doesn't count; nested
   folders belong to the outer project; the home folder is never a project.
6. "Lately" means the last 14 days, falling back to the 10 most recent files.
7. The Find tile asks "Where is my resume file?", and CV counts as a résumé.
8. Both parts are built on one branch and merged together, so no version ships tiles that
   answer wrongly.
