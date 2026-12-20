# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_ollama_llm.py
#  What the Summarizer actually sends to Ollama.
#  A local HTTP stub stands in for the server, so
#  these check the real request on the wire rather
#  than a mocked client.
# ─────────────────────────────────────────

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest

from agents import summarizer as summarizer_module
from agents.query_agent import RetrievedChunk
from agents.summarizer import Summarizer

# A reasoning model streams its hidden thinking first, in its own field.
_STREAM = [
    {"response": "", "thinking": "Let me work this out."},
    {"response": "Raft "},
    {"response": "elects a leader."},
    {"response": "", "done": True},
]

_HISTORY = [
    {"role": "user", "content": "Tell me about Raft"},
    {"role": "assistant", "content": "It is a consensus protocol."},
]


@pytest.fixture
def ollama_server(monkeypatch):
    """A stub Ollama server; yields the list of request bodies it receives."""
    requests: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(body)
            if body.get("stream"):
                parts = _STREAM
            else:
                parts = [{"response": "Raft elects a leader.", "done": True}]
            payload = "".join(json.dumps({"model": "m", **p}) + "\n" for p in parts)
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            self.wfile.write(payload.encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("OLLAMA_HOST", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("OLLAMA_MODEL", "qwen3:14b")
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    yield requests
    server.shutdown()
    server.server_close()


@pytest.fixture
def chunks():
    return [RetrievedChunk("id-0", "Raft elects a leader.", "/d/raft.md",
                           "raft.md", ".md", 0, 21, 0.1)]


def _use_config(monkeypatch, **cfg):
    monkeypatch.setattr(summarizer_module, "_load_config", lambda: cfg)


class TestOllamaRequests:

    def test_shipped_config_thinks_before_answering(self, ollama_server, chunks):
        list(Summarizer().answer_stream("how does Raft work?", chunks))
        assert ollama_server[0]["think"] is True

    def test_thinking_can_be_turned_off_in_config(self, ollama_server, chunks, monkeypatch):
        _use_config(monkeypatch, think=False)
        list(Summarizer().answer_stream("how does Raft work?", chunks))
        assert ollama_server[0]["think"] is False

    def test_query_rewrite_never_thinks(self, ollama_server, monkeypatch):
        """Rewording a follow-up is simple, and it delays the search itself."""
        _use_config(monkeypatch, think=True)
        Summarizer().rewrite_query("what about it?", _HISTORY)
        assert ollama_server[0]["think"] is False

    def test_generation_settings_come_from_config(self, ollama_server, chunks, monkeypatch):
        _use_config(monkeypatch, num_ctx=4096, temperature=0.3, max_tokens=99)
        list(Summarizer().answer_stream("how does Raft work?", chunks))
        sent = ollama_server[0]
        assert sent["model"] == "qwen3:14b"
        assert sent["options"] == {"num_ctx": 4096, "temperature": 0.3, "num_predict": 99}

    def test_num_ctx_env_overrides_config(self, ollama_server, chunks, monkeypatch):
        # The installer writes OLLAMA_NUM_CTX for the GPU's tier.
        _use_config(monkeypatch, num_ctx=12288)
        monkeypatch.setenv("OLLAMA_NUM_CTX", "4096")
        list(Summarizer().answer_stream("how does Raft work?", chunks))
        assert ollama_server[0]["options"]["num_ctx"] == 4096

    def test_bad_num_ctx_env_falls_back(self, ollama_server, chunks, monkeypatch):
        _use_config(monkeypatch, num_ctx=12288)
        monkeypatch.setenv("OLLAMA_NUM_CTX", "lots")
        list(Summarizer().answer_stream("how does Raft work?", chunks))
        assert ollama_server[0]["options"]["num_ctx"] == 12288

    def test_shipped_config_limits_the_context_window(self, ollama_server, chunks):
        """Left unset, Ollama reserves qwen3's full 40,960 tokens, which pushes
        the model partly off a 16 GB GPU and slows generation about 8x."""
        list(Summarizer().answer_stream("how does Raft work?", chunks))
        assert 8192 <= ollama_server[0]["options"]["num_ctx"] <= 16384

    def test_stream_yields_the_answer_without_thinking(self, ollama_server, chunks):
        tokens = list(Summarizer().answer_stream("how does Raft work?", chunks))
        assert tokens == ["Raft ", "elects a leader."]

    def test_answer_returns_the_full_text(self, ollama_server, chunks):
        assert Summarizer().answer("q", chunks).text == "Raft elects a leader."
