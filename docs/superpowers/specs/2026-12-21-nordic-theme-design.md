# Nordic theme: light and dark, following Windows

**Status:** design · 2026-12-21 · branch `feature/nordic-theme`

## Intent

Take Memex's look "one notch up": a classic, minimalist **light** theme, with a **dark twin**, across
everything a person sees — the Streamlit app (chat, sidebar, analytics, model setup) and the
installer's windows (setup wizard and uninstaller).

The user picked the **Nordic** direction from four browser mockups (Paper, Graphite, Nordic, Sage):
cool, crisp white with slate-grey chrome and one calm blue accent; the dark twin is deep navy.
The mockup is kept at `.superpowers/brainstorm/1124-1797875585/content/theme-directions.html`
(card C).

Memex **follows the Windows light/dark setting** by default, and the sidebar has an override:
**System · Light · Dark**.

## Goals

- Nordic light and Nordic dark, applied everywhere: every `.memex-*` component, Streamlit's own
  widgets (chat input, buttons, selects, expanders, dataframes, popovers, toasts), the Altair
  charts, the model setup page, the installer wizard and the uninstaller.
- Mode = the override if set, otherwise the operating system's setting.
- The override is remembered between visits and takes effect without restarting Memex.
- **One source of truth** for colours: a single palette file with both modes; the CSS, Streamlit's
  theme options and the installer's Qt stylesheet are all generated from it.
- Text and marks meet WCAG AA in both modes (body text ≥ 4.5:1 on every surface it sits on; large
  text, icons and chart marks ≥ 3:1).

## Non-goals

- No layout changes: the sidebar, chat, analytics and setup screens keep their structure.
- No move away from Streamlit and no native window (discussed and deferred to a later version).
- No new fonts: Inter and Fira Code stay; no serif.
- No logo redesign (unless it fails the check below).
- The installer mockup in `docs/installer-mockup/` is a historical design artefact and is not
  re-themed.

## Anti-goals (failure even if it "works")

- **Dark mode quietly rotting**: a token added for one mode and not the other, or a colour
  hard-coded outside the palette. Tests must make this impossible to merge.
- Streamlit's native widgets in one mode while Memex's own components are in the other.
- Light mode that is merely the dark theme inverted: low-contrast greys, glowing shadows, a
  turquoise that can't be read on white.
- A visible flash of the wrong theme on every interaction.

## Constraints

- **Streamlit is pinned at 1.36.0.** It re-sends the theme (`_populate_theme_msg` in
  `streamlit/runtime/app_session.py`) with every new-session message, i.e. on every script run.
  Theme options can be changed at runtime with `st._config.set_option("theme.<name>", value)`
  followed by `st.rerun()`. This is a private API — see *Spike first*.
- **The installer must not import Streamlit** or any of `installer/build.py`'s `FORBIDDEN` modules.
  `ui/__init__.py` imports `ui.model_setup`, which imports Streamlit, so the palette **cannot**
  live under `ui/`. It goes in `utils/palette.py`, standard library only (the installer already
  imports `utils.system_check`, so `utils` is in the frozen exe).
- Installer: PySide6-Essentials 6.12 (no WebEngine). Qt ≥ 6.5 offers
  `QGuiApplication.styleHints().colorScheme()` and a `colorSchemeChanged` signal.
- Everything stays local and offline: no CDN fonts, no network calls.
- The UI must be reachable only from this computer (unchanged; `.streamlit/config.toml`
  `server.address`).
- 856 tests pass today; they must still pass, with the drift tests replaced as below.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A — chosen** | **One shared palette file** (`utils/palette.py`) with `LIGHT` and `DARK` dicts of role-named tokens. Generated from it: the CSS `:root` variables, Streamlit's theme options at runtime, the installer QSS. | Bigger refactor up front (about four files). Afterwards one place to change a colour; drift is structurally impossible. |
| B | Keep the three copies (`ui/styles.py`, `.streamlit/config.toml`, `installer/ui/tokens.py`), each gaining a dark and light set; extend the drift test. | Less refactoring, double the duplication; the classic way dark mode breaks months later. |
| C | Use Streamlit's built-in theme menu (no `[theme]` in config: it follows the OS and offers System/Light/Dark under ⋮). | The override is hidden in Streamlit's menu, native widgets get Streamlit's default red rather than Nordic blue, and Memex's own CSS cannot tell which mode was chosen. Rejected. |

The user chose **A**.

## Design

### 1. The palette — `utils/palette.py`

- `LIGHT: dict[str, str]` and `DARK: dict[str, str]`, **the same keys**, named by role (the roles
  in today's `:root` block: `bg`, `panel`, `card`, `track`, `border`, `border-strong`, `heading`,
  `text`, `text-dim`, `text-muted`, `text-faint`, `accent-1…4`, `accent-soft`, `accent-faint`,
  `accent-tint`, `accent-edge`, `accent-glow`, `on-accent`, `ok-*`, `busy-*`, `err-*`,
  `series-1`, `series-2`, `shadow-sm/md/lg`). Radii and fonts are not colours and stay in the CSS.
- `palette(mode: str) -> dict[str, str]` for `"light"` / `"dark"`.
- `streamlit_theme(mode) -> dict` — the values for Streamlit's `theme.base`, `primaryColor`,
  `backgroundColor`, `secondaryBackgroundColor`, `textColor`.
- Starting values (from the chosen mockup; the builder derives the remaining roles to fit them
  and to pass the contrast tests):

  | Role | Light | Dark |
  |---|---|---|
  | `bg` | `#F8FAFC` | `#0B1220` |
  | `panel` (sidebar) | `#EEF2F6` | `#111A2B` |
  | `card` | `#FFFFFF` | `#172235` |
  | `border` | `#DCE3EA` | `#24324A` |
  | `heading` | `#0F172A` | `#F1F5F9` |
  | `text` | `#1E293B` | `#E2E8F0` |
  | `text-muted` | `#5B6779` | `#94A3B8` |
  | `accent-3` (the accent) | `#2F5BD3` | `#7AA2FF` |
  | `accent-tint` | `#E8EEFC` | `#1A2A4A` |
  | `on-accent` | `#FFFFFF` | `#0B1220` |
  | `ok-fg` | `#2E7D4F` | `#6FCF97` |

- The **accent-role ordering** stays: `accent-1` carries the most contrast against `bg`,
  `accent-4` the least. In light mode that means `accent-1` is the darkest blue; in dark mode the
  lightest.
- **Status colours** stay green / amber / red, retuned per mode (light: deep foregrounds on pale
  tints; dark: today's approach on navy).
- **Chart series**: `series-1` is a blue (the accent family, stepped into the band chart marks
  need); `series-2` stays a second hue clear of blue and of the status hues. Validated as a pair
  in *both* modes against `bg` and `card`, for normal vision and the common colour-vision
  deficiencies (today's comment in `styles.py` describes the method).
- **Shadows**: light mode uses soft, low-alpha slate shadows; dark mode uses little or none
  (elevation comes from lighter surfaces, as today).

### 2. Choosing the mode — `utils/appearance.py` (standard library only)

- `system_mode() -> "light" | "dark"`:
  - Windows: `HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize`,
    value `AppsUseLightTheme` (1 → light, 0 → dark), via `winreg`.
  - Linux: best effort — `gsettings get org.gnome.desktop.interface color-scheme`
    (`'prefer-dark'` → dark), with a short timeout.
  - Anything missing or failing → `"light"`.
- `preference() -> "system" | "light" | "dark"`, read from **`MEMEX_THEME`** in `env_file()`
  (the same `.env` that already remembers the model choices, in the data folder when installed,
  the project root in a clone). Unknown or missing → `"system"`.
- `save_preference(value)` writes `MEMEX_THEME` with the same line-preserving `.env` update the
  model setup uses (factor that into a shared helper rather than a third copy).
- `resolved_mode() -> "light" | "dark"` = the preference, or `system_mode()` for `"system"`.

### 3. The Streamlit app

- **Every script run**, early in `ui/app.py`'s `main()` (before any element is drawn):
  1. `mode = resolved_mode()` (a registry read; cheap).
  2. If Streamlit's current `theme.*` options differ from `streamlit_theme(mode)`, set them with
     `st._config.set_option`. This is the only place the private API is used; wrap it in one small
     function with a comment explaining why.
  3. Inject the CSS for **the mode Streamlit was sent on this run** (the options as they stood
     before step 2), so Memex's components and Streamlit's widgets never disagree.
- **When to rerun** *(designer's call)*: `st.rerun()` immediately **only when the change comes
  from the override switch** (a radio keeps its value across a rerun). When the change comes from
  Windows, do **not** rerun: the run that notices it is a user action (a chat question, *Launch
  Index*, *Delete this chat*, *Health check*), and a rerun would silently drop that input, because
  button clicks and `st.chat_input` submissions don't survive it. The new mode then appears at the
  next interaction.
- **First load after launch** *(designer's call)*: `main.py`'s `launch_streamlit` passes the
  resolved mode's values as `--theme.*` flags, so a dark-mode user doesn't see a light flash
  before the first script run.
- **CSS**: `MEMEX_CSS` keeps its rules but no longer contains a hard-coded `:root` block. The
  `:root { --token: value; … }` block is generated from `palette(mode)` and prepended at
  injection time. No rule below `:root` may contain a colour literal (a test enforces it).
- `css_token(name)` becomes `css_token(name, mode=None)` reading the palette (defaulting to the
  resolved mode), so `ui/analytics.py` gets the right chart colours.
- `.streamlit/config.toml` keeps a `[theme]` block holding the **light** values as the cold-start
  default (what Streamlit shows before the first script run); its header comment says the values
  are generated defaults and the palette is the source of truth. A test checks they match
  `streamlit_theme("light")`.
- **Gradients are removed** (minimalist): titles and answer headings become flat `heading`
  colour; the decorative header rule becomes a flat hairline in `border`. The `--accent-title`
  token and the comments describing the gradient rule are deleted.
- **The override control**: in the sidebar, near *Change models* / *Health check*: a compact
  three-way choice **System · Light · Dark** (Streamlit 1.36 has no segmented control:
  a horizontal `st.radio` is the expected tool; the builder chooses). Changing it saves the
  preference and reruns. It is always visible, not tucked in a popover.
- **Screens without a sidebar** *(designer's call)*: model setup (first run and *Change models*)
  and *Ready to index* return before the sidebar is drawn. They follow the saved preference or
  the system mode, with no switch of their own; adding one would change their layout (a non-goal).
- **Following Windows while open**: the system mode is re-read on every script run, so a change
  in Windows shows up one interaction after it is noticed (see *When to rerun*). No background
  polling.
- **Logo** *(designer's call)*: `images/brain.png` is unchanged. It is pink `#FF76B4` and cyan
  `#66F1FF` with black outlines: on navy the fills carry the shape (as they do on today's black,
  where the outlines are about 1:1), and on white the outlines carry it (about 19:1). The logo is
  exempt from the 3:1 icon target in *Goals*, the same judgement the current theme accepts.

### 4. The installer (wizard and uninstaller)

- `installer/ui/tokens.py` stops holding colours: `stylesheet(mode, sans, mono, check_icon)` builds
  the QSS from `utils.palette.palette(mode)`. Its rules keep reading tokens only.
- Mode at launch: Qt's `styleHints().colorScheme()` (Dark → dark, Light or Unknown →
  `utils.appearance.system_mode()` as a fallback). The installer has **no override**: it runs once.
  Reacting to `colorSchemeChanged` live is a nice-to-have, not required.
- `GradientTitle` becomes a plain bold title in `heading` colour (rename it, e.g. `PageTitle`).
- The checkbox tick (`installer/assets/check.svg`) hard-codes `#0f1215`. Generate the tick SVG
  per mode with the `on-accent` colour (write it to a temp file or embed it as a data URI if Qt's
  QSS accepts that), so it stays visible on the accent fill in both modes.
- The installer's `.ico`/`.png` app icons are unchanged.

### 5. Tests

Replace `tests/installer/test_theme.py::test_tokens_match_the_app` and the `:root`-parsing tests in
`tests/test_analytics.py` with:

- `LIGHT` and `DARK` have exactly the same keys.
- Every `var(--x)` used in `MEMEX_CSS`, every token used by the QSS, and every `css_token` name
  used in `ui/analytics.py` exists in the palette.
- No colour literal (`#…`, `rgb(`, `rgba(`, `hsl(`) in `MEMEX_CSS` or the QSS template outside the
  generated `:root`; no colour literal in `ui/*.py` or `installer/ui/*.py` outside `utils/palette.py`.
- Contrast: for both modes, each text role against each surface it is used on meets the targets in
  *Goals* (a small WCAG contrast function in the test is enough).
- `system_mode()` with `winreg` mocked (1, 0, key missing) and on non-Windows;
  `preference()` / `save_preference()` round-trip through a temp `.env`, unknown values → system.
- `.streamlit/config.toml` `[theme]` equals `streamlit_theme("light")`.
- The existing Qt theme test (`tests/installer/test_theme_qt.py`) runs for both modes.

### 6. Spike first

Before any other work, prove the runtime switch on Streamlit 1.36: a throwaway script that flips
`theme.base` / colours with `st._config.set_option` + `st.rerun()` from a button, confirming that
native widgets (chat input, button, selectbox, expander, dataframe) change mode **without a page
reload** and without a visible flash. **If it does not work, stop and report back**: the fallback
(the mode applies at the next launch, plus a "Restart to apply" note) changes what the user gets,
so it is their decision.

### 7. Docs

- `ui/styles.py` and `installer/ui/tokens.py` header comments rewritten for the palette
  (role names, the accent ordering, why gradients are gone).
- README: re-take `images/screenshot-chat.png` and `images/screenshot-analytics.png` in light mode;
  one sentence in *Using Memex* about the System / Light / Dark switch and that Memex follows
  Windows by default.
- `CLAUDE.md`-style project notes are untouched (none describe colours).

## Left to the builder

- Exact values for the roles not in the starting table, within the contrast tests and the look of
  the mockup.
- The chart series colours (validated as described).
- The exact control and placement of the switch in the sidebar, within section 3.
- How the `.env` writer is shared between model setup and the theme preference.
- Whether the installer reacts to live Windows theme changes.
