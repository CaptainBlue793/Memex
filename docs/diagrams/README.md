# Diagrams

The diagrams in the main README, `docs/guide.md`, `docs/how-it-works.md` and `docs/releasing.md`
are SVG files in `images/diagrams/`, rendered from the Mermaid sources in this folder. GitHub's own Mermaid
renderer cannot load icon packs, so those pages show pre-rendered images, with the product icons (Streamlit, ChromaDB, SQLite, Hugging Face,
Ollama) drawn into the boxes.

| Source | Diagram |
|---|---|
| `01-system-overview.mmd` | System overview |
| `02-indexing.mmd` | Indexing a file |
| `03-answering.mmd` | Answering a question |
| `04-startup.mmd` | Opening the app |
| `05-data-storage.mmd` | Data storage |
| `06-install.mmd` | Installing on Windows (`docs/guide.md`, *Install on Windows*) |
| `07-release.mmd` | Releasing (`docs/releasing.md`) |
| `classes.mmd` | The colour classes the flowcharts share |

To change a diagram, edit its `.mmd` file, then render them all again:

```bash
cd docs/diagrams
npm install      # once
npm run render   # writes images/diagrams/*.svg
```

Rendering uses an installed Chrome or Edge. Set `CHROME_PATH` to use another browser.

## Icon markers

| Marker | Where | Effect |
|---|---|---|
| `{icon:SET:NAME}` | a flowchart label | The icon, above the label's text |
| `{icon:file:PATH}` | a flowchart label | The same, from an image file (relative to this folder) |
| `%%icon ID SET:NAME` | a sequence diagram | The icon, above participant `ID`'s name |
| `%%icon ID SET:NAME` | an ER diagram | The icon, in front of table `ID`'s name |
| `%%include FILE` | any source | Replaced by the contents of `FILE` |

`SET:NAME` is an [Iconify](https://icon-sets.iconify.design/) icon from the `logos`, `devicon` or
`tabler` set, for example `logos:chroma`, `devicon:sqlite` or `tabler:search`. To use another set,
add its `@iconify-json/<set>` package to `package.json`.
