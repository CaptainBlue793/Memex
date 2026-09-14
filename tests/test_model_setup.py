# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_model_setup.py
#  Model resolution in ui/model_setup.py. A wrong
#  fallback embedder resets the vector store on
#  startup, so the fallback is pinned down here.
# ─────────────────────────────────────────

from unittest.mock import patch

import pytest

from ui import model_setup


@pytest.fixture
def session():
    state: dict = {}
    with patch.object(model_setup.st, "session_state", state):
        yield state


class TestModelResolution:

    def test_session_choice_wins(self, session, monkeypatch):
        monkeypatch.setenv("EMBED_MODEL", "BAAI/bge-m3")
        session.update(llm_model="phi4", embedding_model="all-mpnet-base-v2")
        assert model_setup.get_selected_models() == ("phi4", "all-mpnet-base-v2")

    def test_without_a_choice_falls_back_to_env(self, session, monkeypatch):
        monkeypatch.setenv("OLLAMA_MODEL", "gemma3:12b")
        monkeypatch.setenv("EMBED_MODEL", "BAAI/bge-m3")
        assert model_setup.get_selected_models() == ("gemma3:12b", "BAAI/bge-m3")

    def test_without_env_falls_back_to_config(self, session, monkeypatch):
        monkeypatch.delenv("OLLAMA_MODEL", raising=False)
        monkeypatch.delenv("EMBED_MODEL", raising=False)
        llm, embed = model_setup.get_selected_models()
        # config.yaml's embedder — never a small hard-coded default whose vector
        # size differs from the index's.
        assert embed == "BAAI/bge-m3"
        assert llm == "qwen3:14b"
