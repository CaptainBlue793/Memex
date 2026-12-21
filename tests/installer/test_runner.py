"""The install engine: steps in order, cancel, pause, retry and rollback."""
import json
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest

from installer import runner, steps
from installer.choices import InstallChoices, InstallRecord, read_record, write_record
from utils.system_check import TIERS


class Rec:
    def __init__(self):
        self.started, self.finished, self.bytes, self.details = [], [], [], []

    def step_started(self, key): self.started.append(key)
    def progress(self, key, done, total): self.bytes.append((key, done, total))
    def detail(self, key, text): self.details.append((key, text))
    def step_finished(self, key): self.finished.append(key)


class FakeRun:
    """Plays canned output for each command; `on` maps a word in the command to a behaviour."""

    def __init__(self, on=None):
        self.calls = []
        self.on = on or {}

    def __call__(self, cmd, *, env, cwd, cancel, on_line):
        self.calls.append((cmd, env, cwd))
        for word, act in self.on.items():
            if word in cmd:
                return act(cancel, on_line)
        if "utils.fetch_models" in cmd:
            on_line(json.dumps({"event": "progress", "done": 5, "total": 10}))
            on_line(json.dumps({"event": "done"}))
        else:
            on_line("Resolved 181 packages")
        return 0

    def ran(self, word):
        return [c for c, _, _ in self.calls if word in c]


def _payload(tmp_path, names=("main.py", "config.yaml", "ui/app.py")):
    z = tmp_path / "payload.zip"
    with zipfile.ZipFile(z, "w") as f:
        for n in names:
            f.writestr(n, f"# {n}\n")
    return z


@pytest.fixture
def make_ctx(tmp_path, monkeypatch):
    monkeypatch.setattr(steps, "_ensure_ollama", lambda ctx: None)
    monkeypatch.setattr(steps, "_make_shortcuts", lambda ctx: None)

    def make(run=None, app=None, payload=None):
        choices = InstallChoices(tier=TIERS[0], app_dir=app or tmp_path / "app dir",
                                 data_dir=tmp_path / "data", folders=["~/Documents"])
        return runner.Context(choices=choices, payload=payload or _payload(tmp_path),
                              uv=Path("uv"), system="Windows", reporter=Rec(),
                              cancel=threading.Event(), run=run or FakeRun())
    return make


def test_fresh_install_runs_every_step_in_order(make_ctx):
    ctx = make_ctx()
    result = runner.run_install(ctx)
    assert result.status == "done", result
    assert ctx.reporter.started == list(runner.STEP_KEYS)
    assert ctx.reporter.finished == list(runner.STEP_KEYS)
    (cmd, env, cwd), = [c for c in ctx.run.calls if "sync" in c[0]]
    assert cmd[1:] == ["sync", "--frozen", "--no-dev"]
    assert Path(env["UV_PYTHON_INSTALL_DIR"]) == ctx.choices.app_dir / "python"
    assert Path(env["UV_PROJECT_ENVIRONMENT"]) == ctx.choices.app_dir / ".venv"
    assert Path(cwd) == ctx.choices.app_dir
    fetches = ctx.run.ran("utils.fetch_models")
    assert [c[c.index("utils.fetch_models") + 1] for c in fetches] == ["llm", "embedder", "reranker"]
    assert "qwen3:14b" in fetches[0]
    env_file = (ctx.choices.data_dir / ".env").read_text(encoding="utf-8")
    assert "OLLAMA_MODEL=qwen3:14b" in env_file.splitlines()
    assert '"~/Documents"' in (ctx.choices.data_dir / "settings.yaml").read_text(encoding="utf-8")
    record = read_record(ctx.choices.app_dir)
    assert record.tier == "high" and "main.py" in record.files
    assert ("llm", 5, 10) in ctx.reporter.bytes


def _cancel_in(word):
    def act(cancel, on_line):
        cancel.set()
        return -1
    return FakeRun({word: act})


def test_cancel_on_fresh_install_removes_only_the_app_folder(make_ctx):
    ctx = make_ctx(run=_cancel_in("llm"))
    ctx.choices.data_dir.mkdir()
    (ctx.choices.data_dir / ".env").write_text("ANTHROPIC_API_KEY=sk-x\n")
    result = runner.run_install(ctx)
    assert (result.status, result.step) == ("cancelled", "llm")
    assert not ctx.choices.app_dir.exists()
    assert (ctx.choices.data_dir / ".env").read_text() == "ANTHROPIC_API_KEY=sk-x\n"


def _existing_install(app):
    (app / ".venv").mkdir(parents=True)
    (app / ".venv" / "x").write_text("venv")
    (app / "models").mkdir()
    (app / "models" / "y").write_text("model")
    (app / "main.py").write_text("old")
    write_record(app, InstallRecord("0.1.0", "D", "high", ["main.py"], "then"))


def test_cancel_during_upgrade_keeps_the_existing_install(make_ctx, tmp_path):
    app = tmp_path / "app dir"
    _existing_install(app)
    ctx = make_ctx(run=_cancel_in("llm"), app=app)
    result = runner.run_install(ctx)
    assert result.status == "cancelled"
    for kept in (".venv/x", "models/y", "main.py", "install.json"):
        assert (app / kept).exists(), kept


def test_failed_step_can_be_retried_from_where_it_stopped(make_ctx):
    def fail(cancel, on_line):
        on_line(json.dumps({"event": "error", "message": "connection reset"}))
        return 1
    ctx = make_ctx(run=FakeRun({"embedder": fail}))
    result = runner.run_install(ctx)
    assert (result.status, result.step) == ("failed", "embedder")
    assert "BAAI/bge-m3" in result.message and "connection reset" in result.message
    assert "Retry" in result.message
    assert ctx.choices.app_dir.exists()          # kept, so Retry has something to resume

    ctx.run = FakeRun()
    ctx.cancel = threading.Event()
    result = runner.run_install(ctx, start_at=result.step)
    assert result.status == "done"
    assert ctx.run.ran("sync") == []
    assert ctx.reporter.started[-3:] == ["reranker", "settings", "shortcuts"]


def test_cancel_after_a_failed_fresh_install_still_cleans_up(make_ctx):
    ctx = make_ctx(run=FakeRun({"embedder": lambda c, o: 1}))
    assert runner.run_install(ctx).status == "failed"
    runner.rollback(ctx)
    assert not ctx.choices.app_dir.exists()


def test_pause_keeps_everything_and_resumes(make_ctx):
    def pause(cancel, on_line):
        ctx.pause.set()
        cancel.set()
        return -1
    ctx = make_ctx(run=FakeRun({"llm": pause}))
    result = runner.run_install(ctx)
    assert (result.status, result.step) == ("paused", "llm")
    assert (ctx.choices.app_dir / "main.py").exists()

    ctx.run, ctx.cancel, ctx.pause = FakeRun(), threading.Event(), threading.Event()
    assert runner.run_install(ctx, start_at="llm").status == "done"
    assert ctx.run.ran("sync") == []


def test_unexpected_error_in_a_step_is_a_retryable_failure(make_ctx, monkeypatch):
    def broken(ctx):
        raise PermissionError("access denied: .env")
    monkeypatch.setitem(steps.STEPS, "settings", broken)
    result = runner.run_install(make_ctx())
    assert (result.status, result.step) == ("failed", "settings")
    assert "access denied" in result.message and "Retry" in result.message


def test_upgrade_removes_files_dropped_from_the_payload(make_ctx, tmp_path):
    app = tmp_path / "app dir"
    _existing_install(app)
    (app / "old.py").write_text("gone soon")
    write_record(app, InstallRecord("0.1.0", "D", "high", ["main.py", "old.py"], "then"))
    ctx = make_ctx(app=app)
    steps.STEPS["unpack"](ctx)
    assert not (app / "old.py").exists()
    assert (app / ".venv" / "x").exists() and (app / "main.py").read_text() == "# main.py\n"


def test_payload_cannot_write_outside_the_app_folder(make_ctx, tmp_path):
    ctx = make_ctx(payload=_payload(tmp_path, names=("main.py", "../evil.py")))
    with pytest.raises(runner.StepError):
        steps.STEPS["unpack"](ctx)
    assert not (tmp_path / "evil.py").exists()


def test_run_streaming_kills_on_cancel():
    cancel = threading.Event()
    lines = []

    def on_line(line):
        lines.append(line)
        cancel.set()

    start = time.monotonic()
    code = runner.run_streaming(
        [sys.executable, "-c", "import time; print('hi', flush=True); time.sleep(60)"],
        env=None, cwd=None, cancel=cancel, on_line=on_line)
    assert code == -1
    assert lines == ["hi"]
    assert time.monotonic() - start < 10


def test_run_streaming_returns_the_exit_code():
    lines = []
    code = runner.run_streaming([sys.executable, "-c", "print('a'); print('b'); raise SystemExit(3)"],
                                env=None, cwd=None, cancel=threading.Event(), on_line=lines.append)
    assert (code, lines) == (3, ["a", "b"])


def test_shortcuts_are_recorded_for_uninstall(make_ctx, monkeypatch):
    monkeypatch.setattr(steps, "_make_shortcuts", lambda ctx: [r"C:\Desk\Memex.lnk"])
    ctx = make_ctx()
    assert runner.run_install(ctx).status == "done"
    assert read_record(ctx.choices.app_dir).shortcuts == [r"C:\Desk\Memex.lnk"]
    assert (ctx.choices.app_dir / "installer-assets" / "memex.ico").is_file()


# ── final-review fixes ───────────────────────────────────────────

def test_model_download_is_told_where_ollama_is(make_ctx, monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "0.0.0.0")
    ctx = make_ctx()
    assert runner.run_install(ctx).status == "done"
    (llm,) = [c for c in ctx.run.ran("utils.fetch_models") if "llm" in c]
    assert llm[llm.index("--ollama-host") + 1] == "http://127.0.0.1:11434"


def test_an_interrupted_fresh_install_is_marked_and_cleaned_up_next_time(make_ctx, tmp_path):
    from installer.choices import INSTALLING_MARKER
    ctx = make_ctx(run=FakeRun({"sync": lambda c, o: 1}))
    assert runner.run_install(ctx).status == "failed"
    assert (ctx.choices.app_dir / INSTALLING_MARKER).exists()     # the process "dies" here
    again = make_ctx(run=_cancel_in("llm"))
    assert runner.run_install(again).status == "cancelled"
    assert not again.choices.app_dir.exists()


def test_a_finished_install_has_no_marker(make_ctx):
    from installer.choices import INSTALLING_MARKER
    ctx = make_ctx()
    assert runner.run_install(ctx).status == "done"
    assert not (ctx.choices.app_dir / INSTALLING_MARKER).exists()


def test_cancel_during_an_update_lets_the_python_step_finish(make_ctx, tmp_path):
    app = tmp_path / "app dir"
    _existing_install(app)
    seen = []

    def sync(cancel, on_line):
        ctx.cancel.set()                 # the person presses Cancel while uv runs
        seen.append(cancel.is_set())
        return 0
    ctx = make_ctx(run=FakeRun({"sync": sync}), app=app)
    result = runner.run_install(ctx)
    assert seen == [False]               # uv was not stopped halfway
    assert (result.status, result.step) == ("cancelled", "ollama")
    assert (app / ".venv" / "x").exists()


def test_cancel_during_an_update_unpacks_every_file(make_ctx, tmp_path):
    app = tmp_path / "app dir"
    _existing_install(app)
    ctx = make_ctx(app=app)
    ctx.cancel.set()
    steps.STEPS["unpack"](ctx)
    assert (app / "ui" / "app.py").exists() and (app / "config.yaml").exists()


def test_shortcuts_step_copies_the_uninstaller_when_frozen(make_ctx, monkeypatch, tmp_path):
    exe = tmp_path / "MemexSetup.exe"
    exe.write_bytes(b"setup")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    ctx = make_ctx()
    assert runner.run_install(ctx).status == "done"
    assert (ctx.choices.app_dir / "uninstall.exe").read_bytes() == b"setup"


def test_shortcuts_step_copies_nothing_from_source(make_ctx, monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    ctx = make_ctx()
    assert runner.run_install(ctx).status == "done"
    assert not (ctx.choices.app_dir / "uninstall.exe").exists()
