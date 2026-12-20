"""utils.fetch_models: model downloads that report bytes, for the installer."""
import json
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from types import SimpleNamespace

import pytest

from utils import fetch_models as fm


def test_pull_progress_sums_layers():
    stream = [
        {"status": "pulling manifest"},
        {"status": "pulling a", "digest": "sha256:a", "total": 100, "completed": 10},
        {"status": "pulling b", "digest": "sha256:b", "total": 50},
        {"status": "pulling a", "digest": "sha256:a", "total": 100, "completed": 100},
        {"status": "pulling b", "digest": "sha256:b", "total": 50, "completed": 30},
        {"status": "success"},
    ]
    seen = list(fm.pull_progress(stream))
    assert seen[0] == (10, 100)
    assert seen[-1] == (130, 150)


def test_pull_error_line_raises():
    with pytest.raises(RuntimeError, match="pull model manifest: file does not exist"):
        list(fm.pull_progress([{"error": "pull model manifest: file does not exist"}]))


def test_cli_reports_an_unreachable_ollama_as_an_error(capsys):
    code = fm.main(["llm", "--model", "qwen3:4b", "--ollama-host", "http://127.0.0.1:9"])
    assert code == 1
    last = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert last["event"] == "error" and last["message"]


def _serve(lines):
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            for line in lines:
                self.wfile.write((json.dumps(line) + "\n").encode())
                self.wfile.flush()

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    return server, seen


def test_pull_against_a_fake_server():
    server, seen = _serve([
        {"status": "pulling manifest"},
        {"status": "pulling a", "digest": "sha256:a", "total": 100, "completed": 40},
        {"status": "success"},
    ])
    events = []
    try:
        fm.pull_ollama("qwen3:4b", f"127.0.0.1:{server.server_port}", events.append)
    finally:
        server.shutdown()
    assert seen == [{"model": "qwen3:4b", "stream": True}]
    assert events[-1] == {"event": "done"}
    assert any(e["event"] == "progress" and e["total"] > 0 for e in events)


def test_pull_that_ends_without_success_is_an_error():
    server, _ = _serve([{"status": "pulling a", "digest": "sha256:a", "total": 9, "completed": 1}])
    try:
        with pytest.raises(RuntimeError):
            fm.pull_ollama("qwen3:4b", f"http://127.0.0.1:{server.server_port}", lambda e: None)
    finally:
        server.shutdown()


def _info(*files):
    return SimpleNamespace(siblings=[SimpleNamespace(rfilename=n, size=s) for n, s in files])


def test_hf_expected_bytes_skips_onnx(monkeypatch):
    monkeypatch.setattr(fm.HfApi, "model_info", lambda self, repo, files_metadata: _info(
        ("pytorch_model.bin", 10), ("onnx/model.onnx", 99), ("config.json", 1)))
    assert fm.hf_expected_bytes("BAAI/bge-m3") == 11


def test_hf_expected_bytes_counts_safetensors_instead_of_bin(monkeypatch):
    monkeypatch.setattr(fm.HfApi, "model_info", lambda self, repo, files_metadata: _info(
        ("pytorch_model.bin", 10), ("model.safetensors", 12), ("config.json", 1)))
    assert fm.hf_expected_bytes("x/y") == 13


def test_hf_expected_bytes_is_zero_when_the_hub_fails(monkeypatch):
    def boom(self, repo, files_metadata):
        raise OSError("offline")
    monkeypatch.setattr(fm.HfApi, "model_info", boom)
    assert fm.hf_expected_bytes("x/y") == 0


def test_fetch_hf_reports_the_cache_growing_then_done(tmp_path):
    folder = tmp_path / "models--x--y"

    def load(repo):
        folder.mkdir()
        for _ in range(4):
            with open(folder / "blob", "ab") as f:
                f.write(b"x" * 25)
            time.sleep(0.05)

    events = []
    fm.fetch_hf("embedder", "x/y", events.append, load=load, cache=tmp_path,
                expected=100, interval=0.02)
    progress = [e for e in events if e["event"] == "progress"]
    assert events[-1] == {"event": "done"}
    assert progress[-1] == {"event": "progress", "done": 100, "total": 100}
    assert all(p["done"] <= 99 for p in progress[:-1])


def test_fetch_hf_load_failure_raises(tmp_path):
    def load(repo):
        raise OSError("disk full")
    with pytest.raises(OSError, match="disk full"):
        fm.fetch_hf("reranker", "x/y", lambda e: None, load=load, cache=tmp_path,
                    expected=10, interval=0.01)


@pytest.mark.parametrize("host, url", [
    ("0.0.0.0", "http://127.0.0.1:11434"),
    ("127.0.0.1:9999", "http://127.0.0.1:9999"),
    ("http://gpu-box:11434/", "http://gpu-box:11434"),
    ("http://gpu-box", "http://gpu-box:11434"),
])
def test_ollama_host_gets_ollamas_default_port(host, url):
    assert fm._base_url(host) == url
