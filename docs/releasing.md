# Releasing Memex for Windows

A release is one `MemexSetup.exe` attached to a GitHub release, with `SHA256SUMS.txt` and
`THIRD-PARTY-NOTICES.txt`. The README's download link always serves the latest release's exe.

The exe is built on Windows from a clean tree at a tag. The wizard inside it and the Memex
files it installs come from the same commit, so the build refuses anything else.

<p align="center">
  <img src="../images/diagrams/07-release.svg" alt="Releasing: set the version, run the tests and tag; the build checks the tree and tag, builds the exe with PyInstaller and bundled uv, and checks its size and libraries; the exe is tested on a clean machine and as an update, then pushed, released on GitHub and its download link checked">
</p>

## Checklist

1. **Version.** Set `__version__` in `installer/__init__.py` and `version` in `pyproject.toml` (for
   example `0.2.0`), run `uv lock`, and commit.
   An install records this version, and *Installed apps* shows it.
2. **Tests.** `uv run --group installer --group release pytest tests -q` passes.
3. **Tag.** `git tag v0.2.0` on that commit (the tag must be `v` + `__version__`).
4. **Build** in the separate build environment, so none of Memex's own libraries can end up
   in the exe:

   ```bat
   set UV_PROJECT_ENVIRONMENT=installer/build/venv
   uv run --only-group release python -m installer.build --release --ref v0.2.0
   ```

   The build fails on a dirty tree, a tag that isn't HEAD or doesn't match `__version__`, an exe
   of 150 MB or more, or an exe containing torch, transformers, sentence-transformers,
   chromadb, streamlit or LangChain. It prints the size and the sha256, and writes
   `installer/build/dist/MemexSetup.exe` and `SHA256SUMS.txt`.
5. **Clean-machine test** in Windows Sandbox: `installer/sandbox/README.md`. Do a full
   install, then an uninstall from *Installed apps*.
6. **Update test** on a PC with the previous release installed: run the new exe over it. The
   folders and index are kept, and `uninstall.exe` in the app folder is the new one.
7. **Publish:**

   ```bash
   git push origin main v0.2.0
   gh release create v0.2.0 installer/build/dist/MemexSetup.exe installer/build/dist/SHA256SUMS.txt \
       installer/assets/THIRD-PARTY-NOTICES.txt --title "Memex 0.2.0" --notes-file <notes.md>
   ```

8. **Check the link:** `curl -sIL https://github.com/CaptainBlue793/Memex/releases/latest/download/MemexSetup.exe`
   ends in `200`, with the same size as the built file.

## What's pinned

| Thing | Where | How to bump |
|---|---|---|
| uv bundled in the exe | `UV_VERSION`, `UV_SHA256` in `installer/build.py` | Take the hash from the release's `uv-x86_64-pc-windows-msvc.zip.sha256` |
| PySide6 | `release` group in `pyproject.toml` | Keep it equal to the `installer` group's locked version |
| PyInstaller | `uv.lock` | `uv lock --upgrade-package pyinstaller` |

## Not signed

The exe isn't code-signed, so SmartScreen warns on first run; the README explains *More info →
Run anyway*. Signing needs a certificate (about $100–400 a year) and is a later step.
