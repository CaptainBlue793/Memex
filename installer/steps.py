"""The eight install steps. Each takes the Context and reports its own start and finish."""
from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import zipfile
from collections.abc import Callable
from datetime import datetime
from pathlib import Path, PurePosixPath

from installer import __version__
from installer.bundle import is_frozen
from installer.choices import (INSTALLING_MARKER, RECORD_FILE, InstallRecord, model_env,
                               read_record, update_env, update_settings, write_record)
from installer.ollama_setup import ollama_host
from installer.runner import STEP_KEYS, Cancelled, Context, StepError
from utils.system_check import EMBED_MODEL, RERANKER_MODEL

# Never deleted or overwritten when an install is updated.
KEEP = (".venv", "python", "models", "uv-cache", "installer-assets", "install.json")
ASSETS = Path(__file__).resolve().parent / "assets"


def _step(key: str):
    def wrap(fn: Callable[[Context], None]) -> Callable[[Context], None]:
        def run(ctx: Context) -> None:
            ctx.reporter.step_started(key)
            fn(ctx)
            ctx.reporter.step_finished(key)
        run.__name__ = fn.__name__
        return run
    return wrap


def _check_cancel(ctx: Context) -> None:
    if ctx.cancel.is_set():
        raise Cancelled()


def _payload_names(ctx: Context) -> list[str]:
    with zipfile.ZipFile(ctx.payload) as z:
        return [n for n in z.namelist() if not n.endswith("/")]


def _clean_env(**extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "PYTHONHOME", "PYTHONPATH")}
    env.update(extra)
    return env


@_step("unpack")
def unpack(ctx: Context) -> None:
    app = Path(ctx.choices.app_dir)
    root = app.resolve() if app.exists() else app.absolute()
    old = read_record(app)
    with zipfile.ZipFile(ctx.payload) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        for name in names:
            parts = PurePosixPath(name).parts
            if ".." in parts or PurePosixPath(name).is_absolute() or ":" in name:
                raise StepError(f"The setup file is damaged ({name!r}). Download Memex setup again.")
        app.mkdir(parents=True, exist_ok=True)
        if not (app / RECORD_FILE).exists():
            (app / INSTALLING_MARKER).write_text("", encoding="utf-8")
        for i, name in enumerate(names):
            if ctx.created_app_dir:      # an update always finishes this quick step: no half-old source
                _check_cancel(ctx)
            if PurePosixPath(name).parts[0] in KEEP:
                continue
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(name))
            ctx.reporter.progress("unpack", i + 1, len(names))
    if old:
        for gone in set(old.files) - set(names):
            if PurePosixPath(gone).parts and PurePosixPath(gone).parts[0] not in KEEP \
                    and ".." not in PurePosixPath(gone).parts:
                (root / gone).unlink(missing_ok=True)


@_step("python")
def python(ctx: Context) -> None:
    app = Path(ctx.choices.app_dir)
    env = _clean_env(
        UV_PYTHON_INSTALL_DIR=str(app / "python"),
        UV_PROJECT_ENVIRONMENT=str(app / ".venv"),
        UV_PYTHON_PREFERENCE="only-managed",
        UV_CACHE_DIR=str(app / "uv-cache"),
        NO_COLOR="1",
    )
    ctx.reporter.progress("python", 0, 0)
    tail: list[str] = []

    def on_line(line: str) -> None:
        if line.strip():
            tail[:] = [line.strip()]
            ctx.reporter.detail("python", line.strip())

    # Stopping uv halfway would leave an update's working .venv half replaced, so an
    # update lets this step finish; the engine stops before the next one.
    stop = ctx.cancel if ctx.created_app_dir else threading.Event()
    code = ctx.run([str(ctx.uv), "sync", "--frozen", "--no-dev"], env=env, cwd=app,
                   cancel=stop, on_line=on_line)
    if ctx.created_app_dir:
        _check_cancel(ctx)
    if code != 0:
        last = f" ({tail[0]})" if tail else ""
        raise StepError(f"Setting up Python and its libraries failed{last}. Make sure Memex "
                        "isn't running, check your connection and free space, then press Retry.")


def _ensure_ollama(ctx: Context) -> None:
    from installer.ollama_setup import ensure_ollama
    ensure_ollama(ctx)


@_step("ollama")
def ollama(ctx: Context) -> None:
    _ensure_ollama(ctx)


def venv_python(app: Path, system: str) -> Path:
    if system == "Windows":
        return app / ".venv" / "Scripts" / "python.exe"
    return app / ".venv" / "bin" / "python"


def _fetch(ctx: Context, key: str, model: str) -> None:
    app = Path(ctx.choices.app_dir)
    env = _clean_env(HF_HOME=str(app / "models"), PYTHONUTF8="1",
                     HF_HUB_DISABLE_PROGRESS_BARS="1", TQDM_DISABLE="1")
    errors: list[str] = []

    def on_line(line: str) -> None:
        try:
            event = json.loads(line)
        except ValueError:
            if line.strip():
                ctx.reporter.detail(key, line.strip())
            return
        if not isinstance(event, dict):
            return
        if event.get("event") == "progress":
            ctx.reporter.progress(key, int(event.get("done", 0)), int(event.get("total", 0)))
        elif event.get("event") == "error":
            errors.append(str(event.get("message", "")))

    ctx.reporter.progress(key, 0, 0)
    code = ctx.run([str(venv_python(app, ctx.system)), "-m", "utils.fetch_models", key,
                    "--model", model, "--ollama-host", ollama_host()],
                   env=env, cwd=app, cancel=ctx.cancel, on_line=on_line)
    _check_cancel(ctx)
    if code != 0 or errors:
        why = errors[-1] if errors else f"the download stopped (exit code {code})"
        raise StepError(f"Couldn't download {model}: {why}. Check your connection and press Retry.")


@_step("llm")
def llm(ctx: Context) -> None:
    _fetch(ctx, "llm", ctx.choices.tier.llm)


@_step("embedder")
def embedder(ctx: Context) -> None:
    _fetch(ctx, "embedder", EMBED_MODEL)


@_step("reranker")
def reranker(ctx: Context) -> None:
    _fetch(ctx, "reranker", RERANKER_MODEL)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


@_step("settings")
def settings(ctx: Context) -> None:
    data = Path(ctx.choices.data_dir)
    data.mkdir(parents=True, exist_ok=True)
    env_path = data / ".env"
    env_path.write_text(update_env(_read(env_path), model_env(ctx.choices.tier)), encoding="utf-8")
    yaml_path = data / "settings.yaml"
    yaml_path.write_text(update_settings(_read(yaml_path), ctx.choices.folders), encoding="utf-8")


def _make_shortcuts(ctx: Context) -> list[str]:
    """Write the launcher, make the shortcuts and register the app. Returns the shortcut paths."""
    from installer import desktop
    app, data = Path(ctx.choices.app_dir), Path(ctx.choices.data_dir)
    launcher = desktop.write_launcher(ctx.system, app, data)
    made = desktop.create_shortcuts(ctx.system, app, launcher,
                                    desktop=ctx.choices.desktop_shortcut, menu=ctx.choices.start_menu)
    if ctx.system == "Windows":
        desktop.register_windows(app, __version__)
    return [str(p) for p in made]


@_step("shortcuts")
def shortcuts(ctx: Context) -> None:
    app = Path(ctx.choices.app_dir)
    if ASSETS.is_dir():
        shutil.copytree(ASSETS, app / "installer-assets", dirs_exist_ok=True)
    if is_frozen():           # before registering: the Installed-apps entry points at the copy
        from installer import desktop
        desktop.copy_uninstaller(app, Path(sys.executable))
    made = _make_shortcuts(ctx) or []
    write_record(app, InstallRecord(
        version=__version__, data_dir=str(ctx.choices.data_dir), tier=ctx.choices.tier.key,
        files=_payload_names(ctx), installed_at=datetime.now().isoformat(timespec="seconds"),
        shortcuts=made,
    ))
    (app / INSTALLING_MARKER).unlink(missing_ok=True)


STEPS: dict[str, Callable[[Context], None]] = {
    "unpack": unpack, "python": python, "ollama": ollama, "llm": llm,
    "embedder": embedder, "reranker": reranker, "settings": settings, "shortcuts": shortcuts,
}
assert tuple(STEPS) == STEP_KEYS, "STEPS must cover every step, in order"
