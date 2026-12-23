"""Making sure Ollama is installed and running."""
import threading
from pathlib import Path

import pytest

from installer import ollama_setup as os_
from installer.choices import InstallChoices
from installer.runner import Context, StepError
from utils.system_check import TIERS


class Rec:
    def __init__(self):
        self.details = []
        self.bytes = []

    def step_started(self, key): pass
    def step_finished(self, key): pass
    def progress(self, key, done, total): self.bytes.append((done, total))
    def detail(self, key, text): self.details.append(text)


def _ctx(tmp_path, system="Windows", run=None):
    calls = []

    def fake_run(cmd, *, env, cwd, cancel, on_line):
        calls.append(cmd)
        return 0
    c = InstallChoices(tier=TIERS[0], app_dir=tmp_path / "app", data_dir=tmp_path / "data", folders=[])
    ctx = Context(choices=c, payload=tmp_path / "p.zip", uv=Path("uv"), system=system,
                  reporter=Rec(), cancel=threading.Event(), run=run or fake_run)
    return ctx, calls


def _never(*a, **k):
    raise AssertionError("should not be called")


def _answers_after(n):
    seen = {"n": 0}

    def reachable():
        seen["n"] += 1
        return seen["n"] > n
    return reachable


def test_running_ollama_is_left_alone(tmp_path):
    ctx, calls = _ctx(tmp_path)
    os_.ensure_ollama(ctx, reachable=lambda: True, download=_never, start=_never, find=_never)
    assert calls == []


def test_installed_but_stopped_ollama_is_started_not_reinstalled(tmp_path):
    ctx, calls = _ctx(tmp_path)
    started = []
    exe = tmp_path / "ollama app.exe"
    os_.ensure_ollama(ctx, reachable=_answers_after(3), download=_never,
                      start=lambda path, system: started.append(path),
                      find=lambda system: exe, poll_s=0.01)
    assert started == [exe]
    assert calls == []


def test_missing_ollama_on_windows_is_downloaded_and_installed_silently(tmp_path):
    ctx, calls = _ctx(tmp_path)
    downloads, started = [], []
    exe = tmp_path / "ollama app.exe"
    found = iter([None, exe])

    def download(url, dest, on_progress, cancel):
        downloads.append(url)
        on_progress(5, 10)
        Path(dest).write_bytes(b"setup")

    os_.ensure_ollama(ctx, reachable=_answers_after(2), download=download,
                      start=lambda path, system: started.append(path),
                      find=lambda system: next(found), poll_s=0.01)
    assert downloads == [os_.OLLAMA_WINDOWS_URL]
    (cmd,) = calls
    assert cmd[0].endswith("OllamaSetup.exe") and cmd[1:] == os_.SILENT_ARGS
    assert started == [exe]
    assert (5, 10) in ctx.reporter.bytes


def test_failed_ollama_setup_is_retryable(tmp_path):
    ctx, _ = _ctx(tmp_path, run=lambda cmd, **k: 2)
    with pytest.raises(StepError, match="Retry"):
        os_.ensure_ollama(ctx, reachable=lambda: False,
                          download=lambda url, dest, p, c: Path(dest).write_bytes(b"x"),
                          start=_never, find=lambda system: None, poll_s=0.01)


def test_missing_ollama_on_linux_asks_the_user_to_install_it(tmp_path):
    ctx, calls = _ctx(tmp_path, system="Linux")
    with pytest.raises(StepError) as err:
        os_.ensure_ollama(ctx, reachable=lambda: False, download=_never, start=_never,
                          find=lambda system: None)
    assert "curl -fsSL https://ollama.com/install.sh | sh" in str(err.value)
    assert calls == []


def test_ollama_that_never_answers_times_out(tmp_path):
    ctx, _ = _ctx(tmp_path)
    with pytest.raises(StepError, match="Retry"):
        os_.ensure_ollama(ctx, reachable=lambda: False, download=_never,
                          start=lambda path, system: None,
                          find=lambda system: tmp_path / "ollama app.exe",
                          wait_s=0.1, poll_s=0.01)


def test_find_ollama_prefers_the_windows_app(tmp_path):
    app = tmp_path / "Programs" / "Ollama" / "ollama app.exe"
    app.parent.mkdir(parents=True)
    app.write_bytes(b"")
    assert os_.find_ollama("Windows", {"LOCALAPPDATA": str(tmp_path)}, which=lambda n: None) == app
    assert os_.find_ollama("Linux", {}, which=lambda n: "/usr/bin/ollama") == Path("/usr/bin/ollama")
    assert os_.find_ollama("Linux", {}, which=lambda n: None) is None


def test_start_command_per_kind_of_executable():
    assert os_.start_command(Path("C:/O/ollama app.exe")) == [str(Path("C:/O/ollama app.exe"))]
    assert os_.start_command(Path("/usr/bin/ollama")) == [str(Path("/usr/bin/ollama")), "serve"]


@pytest.mark.parametrize("value, expected", [
    (None, "http://127.0.0.1:11434"),
    ("0.0.0.0", "http://127.0.0.1:11434"),
    ("0.0.0.0:9999", "http://127.0.0.1:9999"),
    ("http://gpu-box:11434/", "http://gpu-box:11434"),
])
def test_ollama_host_follows_ollama_host_like_ollama_does(value, expected):
    env = {} if value is None else {"OLLAMA_HOST": value}
    assert os_.ollama_host(env) == expected


def test_download_trusts_the_bundled_roots_when_windows_has_none(monkeypatch):
    """A fresh Windows fetches root certificates lazily, so its store can lack Ollama's."""
    import ssl
    monkeypatch.setattr(ssl, "create_default_context",
                        lambda *a, **k: ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT))
    context = os_._tls_context()
    assert context.cert_store_stats()["x509_ca"] > 50
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname


def test_download_keeps_the_roots_windows_already_trusts(monkeypatch):
    """A company proxy's own root lives only in the Windows store."""
    import ssl
    system = ssl.create_default_context()
    monkeypatch.setattr(ssl, "create_default_context", lambda *a, **k: system)
    assert os_._tls_context() is system


def test_download_uses_that_context(tmp_path, monkeypatch):
    import io
    seen = {}

    class Response(io.BytesIO):
        headers = {"Content-Length": "2"}

    def fake_urlopen(url, **kwargs):
        seen.update(kwargs)
        return Response(b"MZ")
    marker = object()
    monkeypatch.setattr(os_, "_tls_context", lambda: marker)
    monkeypatch.setattr(os_.urllib.request, "urlopen", fake_urlopen)
    os_._download("https://example.test/x.exe", tmp_path / "x.exe", lambda d, t: None,
                  threading.Event())
    assert seen["context"] is marker
    assert (tmp_path / "x.exe").read_bytes() == b"MZ"
