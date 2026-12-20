"""The install engine: runs the steps in order, and handles cancel, pause, retry and rollback.

No Qt here. The UI drives it from a worker thread and listens through a Reporter.

- Cancel (the `cancel` event) stops the current step. On a fresh install
  the app folder is then removed; an existing install is never touched.
- Pause sets `pause` and `cancel`: the step stops, nothing is removed, and
  `run_install(ctx, start_at=result.step)` picks up from that step.
  Ollama and Hugging Face both resume partial downloads.
- A failed step keeps everything, so Retry can resume from it. If the person
  gives up instead, the UI calls rollback().
- The data folder is never removed.
"""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from installer.choices import INSTALLING_MARKER, InstallChoices

STEP_KEYS = ("unpack", "python", "ollama", "llm", "embedder", "reranker", "settings", "shortcuts")
BAR_STEPS = ("python", "ollama", "llm", "embedder", "reranker")   # the five progress bars on screen 6
STEP_LABELS: dict[str, str] = {
    "unpack": "Memex's files",
    "python": "Python and libraries",
    "ollama": "Ollama",
    "llm": "Answer model",
    "embedder": "Search model",
    "reranker": "Ranking model",
    "settings": "Settings",
    "shortcuts": "Shortcuts",
}


class Reporter(Protocol):
    def step_started(self, key: str) -> None: ...
    def progress(self, key: str, done: int, total: int) -> None: ...   # total 0 = indeterminate
    def detail(self, key: str, text: str) -> None: ...                 # latest output line
    def step_finished(self, key: str) -> None: ...


class StepError(Exception):
    """A step failed in a way the person can fix and retry; the message says how."""


class Cancelled(Exception):
    """Raised inside a step when the cancel event stopped it."""


@dataclass
class InstallResult:
    status: str                  # "done" | "cancelled" | "paused" | "failed"
    step: str | None = None      # where it stopped
    message: str = ""


_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def run_streaming(cmd: list[str], *, env: Mapping[str, str] | None, cwd: Path | None,
                  cancel: threading.Event, on_line: Callable[[str], None]) -> int:
    """Run `cmd`, passing each output line to `on_line`. Returns the exit code, or -1 if cancelled."""
    proc = subprocess.Popen(
        cmd, env=None if env is None else dict(env), cwd=cwd,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", bufsize=1,
        creationflags=_NO_WINDOW,
    )

    def watch() -> None:
        while proc.poll() is None:
            if cancel.wait(0.2):
                proc.terminate()
                try:
                    proc.wait(5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                return

    threading.Thread(target=watch, daemon=True).start()
    assert proc.stdout is not None
    for line in proc.stdout:
        on_line(line.rstrip("\r\n"))
    code = proc.wait()
    return -1 if cancel.is_set() else code


@dataclass
class Context:
    choices: InstallChoices
    payload: Path
    uv: Path
    system: str
    reporter: Reporter
    cancel: threading.Event = field(default_factory=threading.Event)
    created_app_dir: bool = False        # set by run_install on a first run
    run: Callable[..., int] = run_streaming
    pause: threading.Event = field(default_factory=threading.Event)


def _rmtree(path: Path, attempts: int = 5) -> None:
    def make_writable(func, p, _exc):
        os.chmod(p, stat.S_IWRITE)
        func(p)

    for attempt in range(attempts):
        if not path.exists():
            return
        try:
            if sys.version_info >= (3, 12):
                shutil.rmtree(path, onexc=make_writable)
            else:  # pragma: no cover
                shutil.rmtree(path, onerror=make_writable)
            return
        except OSError:
            # A process that was just stopped may still hold a file for a moment.
            if attempt == attempts - 1:
                raise
            time.sleep(0.5)


def rollback(ctx: Context) -> None:
    """Remove the app folder if this install created it. The data folder is never removed."""
    if ctx.created_app_dir:
        _rmtree(Path(ctx.choices.app_dir))


def _stopped(ctx: Context, key: str) -> InstallResult:
    if ctx.pause.is_set():
        return InstallResult("paused", key)
    rollback(ctx)
    return InstallResult("cancelled", key)


def run_install(ctx: Context, *, start_at: str | None = None,
                steps: Mapping[str, Callable[[Context], None]] | None = None) -> InstallResult:
    """Run the install steps from `start_at` (default: the first) to the end."""
    if steps is None:
        from installer.steps import STEPS as steps
    if start_at is None:
        app = Path(ctx.choices.app_dir)
        ctx.created_app_dir = not app.exists() or (app / INSTALLING_MARKER).exists()
    keys = STEP_KEYS[STEP_KEYS.index(start_at):] if start_at else STEP_KEYS
    for key in keys:
        if ctx.cancel.is_set():
            return _stopped(ctx, key)
        try:
            steps[key](ctx)
        except Cancelled:
            return _stopped(ctx, key)
        except StepError as e:
            if ctx.cancel.is_set():
                return _stopped(ctx, key)
            return InstallResult("failed", key, str(e))
        except Exception as e:  # noqa: BLE001 — any surprise is a retryable failure
            if ctx.cancel.is_set():
                return _stopped(ctx, key)
            return InstallResult("failed", key,
                                 f"{STEP_LABELS[key]} failed: {e}. Fix that, then press Retry.")
    return InstallResult("done")
