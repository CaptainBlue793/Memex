"""Make sure Ollama is installed and answering before the answer model is downloaded.

1. Already answering: nothing to do.
2. Installed but stopped (after a reboot, or the tray app was closed): start it.
3. Missing on Windows: download Ollama's own setup and run it silently
   (no admin rights needed: it installs for the current user).
4. Missing on Linux: Ollama's installer needs sudo, which this installer
   never runs, so the person is shown the command and asked to Retry.
"""
from __future__ import annotations

import os
import shutil
import ssl
import subprocess
import tempfile
import time
import urllib.request
from collections.abc import Callable, Mapping
from pathlib import Path

import certifi

from installer.runner import Cancelled, Context, StepError
from utils.system_check import ollama_reachable

OLLAMA_WINDOWS_URL = "https://ollama.com/download/OllamaSetup.exe"
# Inno Setup switches (Ollama's setup has unins000.exe beside it). To be verified on a clean machine in Part 3.
SILENT_ARGS = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"]
LINUX_INSTALL = "curl -fsSL https://ollama.com/install.sh | sh"


def ollama_host(env: Mapping[str, str] | None = None) -> str:
    """Ollama's address, honouring OLLAMA_HOST like Ollama itself does."""
    env = os.environ if env is None else env
    host = (env.get("OLLAMA_HOST") or "http://127.0.0.1:11434").strip().rstrip("/")
    if "://" not in host:
        host = "http://" + host
    host = host.replace("://0.0.0.0", "://127.0.0.1")
    if host.count(":") < 2:          # no port given
        host += ":11434"
    return host


def _reachable() -> bool:
    return ollama_reachable(ollama_host())


def find_ollama(system: str, env: Mapping[str, str] | None = None, *,
                which: Callable[[str], str | None] = shutil.which) -> Path | None:
    """Where Ollama is installed, or None."""
    env = os.environ if env is None else env
    if system == "Windows" and env.get("LOCALAPPDATA"):
        app = Path(env["LOCALAPPDATA"]) / "Programs" / "Ollama" / "ollama app.exe"
        if app.is_file():
            return app
    found = which("ollama")
    return Path(found) if found else None


def start_command(exe: Path) -> list[str]:
    """The tray app starts the server itself; the bare binary needs `serve`."""
    if exe.name.lower() == "ollama app.exe":
        return [str(exe)]
    return [str(exe), "serve"]


def _start_detached(exe: Path, system: str) -> None:
    kwargs: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
                    "stderr": subprocess.DEVNULL, "close_fds": True}
    if system == "Windows":
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(start_command(exe), **kwargs)


def _tls_context() -> ssl.SSLContext:
    """The system's trusted roots plus certifi's.

    Windows adds most root certificates only when one of its own components first needs them,
    which Python never triggers, so on a fresh PC the system's roots alone can't verify Ollama.
    """
    context = ssl.create_default_context()
    context.load_verify_locations(certifi.where())
    return context


def _download(url: str, dest: Path, on_progress: Callable[[int, int], None], cancel) -> None:
    with (urllib.request.urlopen(url, timeout=60, context=_tls_context()) as response,
          open(dest, "wb") as out):
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        while chunk := response.read(1 << 20):
            if cancel.is_set():
                raise Cancelled()
            out.write(chunk)
            done += len(chunk)
            on_progress(done, total)


def _wait(ctx: Context, reachable: Callable[[], bool], wait_s: float, poll_s: float) -> None:
    deadline = time.monotonic() + wait_s
    while True:
        if ctx.cancel.is_set():
            raise Cancelled()
        if reachable():
            return
        if time.monotonic() >= deadline:
            raise StepError("Ollama didn't start. Open it from the Start menu, then press Retry.")
        ctx.cancel.wait(poll_s)


def ensure_ollama(ctx: Context, *, reachable: Callable[[], bool] = _reachable,
                  download=_download, start=_start_detached,
                  find: Callable[[str], Path | None] = find_ollama,
                  wait_s: float = 60.0, poll_s: float = 1.0) -> None:
    report = ctx.reporter
    report.progress("ollama", 0, 0)
    if reachable():
        report.detail("ollama", "Ollama is running")
        report.progress("ollama", 1, 1)
        return

    exe = find(ctx.system)
    if exe is None:
        if ctx.system != "Windows":
            raise StepError(f"Ollama isn't installed. Install it with: {LINUX_INSTALL} — then press Retry.")
        with tempfile.TemporaryDirectory(prefix="memex-ollama-") as tmp:
            setup = Path(tmp) / "OllamaSetup.exe"
            report.detail("ollama", "Downloading Ollama…")
            try:
                download(OLLAMA_WINDOWS_URL, setup,
                         lambda done, total: report.progress("ollama", done, total), ctx.cancel)
            except OSError as e:
                raise StepError(f"Couldn't download Ollama: {e}. Check your connection and press Retry.")
            report.detail("ollama", "Installing Ollama…")
            report.progress("ollama", 0, 0)
            code = ctx.run([str(setup), *SILENT_ARGS], env=None, cwd=None, cancel=ctx.cancel,
                           on_line=lambda line: None)
            if ctx.cancel.is_set():
                raise Cancelled()
            if code != 0:
                raise StepError(f"Ollama's setup stopped with code {code}. Press Retry, or install "
                                "Ollama from ollama.com and then press Retry.")
        exe = find(ctx.system)

    if not reachable():
        if exe is not None:
            report.detail("ollama", "Starting Ollama…")
            start(exe, ctx.system)
        _wait(ctx, reachable, wait_s, poll_s)
    report.detail("ollama", "Ollama is running")
    report.progress("ollama", 1, 1)
