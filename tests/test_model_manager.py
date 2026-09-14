# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_model_manager.py
#  Unit tests for utils/model_manager.py.
#  No network and no model downloads: the Ollama
#  HTTP API, the HuggingFace cache and
#  SentenceTransformer are all faked.
# ─────────────────────────────────────────

import json
from unittest.mock import MagicMock, patch

import pytest
import requests

from utils.model_manager import (
    EmbeddingManager,
    OllamaManager,
    validate_models_config,
)


def _response(status: int = 200, text: str = "", payload: dict | None = None, lines=None):
    resp = MagicMock()
    resp.status_code = status
    resp.text = text
    resp.json.return_value = payload or {}
    resp.iter_lines.return_value = lines or []
    resp.raise_for_status.side_effect = (
        requests.HTTPError(f"{status}") if status >= 400 else None
    )
    return resp


TAGS = {
    "models": [
        {"name": "qwen3:14b", "size": 9_300_000_000, "modified_at": "2026-08-01"},
        {"name": "qwen3.6:35b", "size": 512, "modified_at": "2026-08-02"},
    ]
}


# ── OllamaManager ──────────────────────────

class TestOllamaServer:

    def test_strips_trailing_slash_from_host(self):
        mgr = OllamaManager("http://box:11434/")
        assert mgr.api_tags == "http://box:11434/api/tags"
        assert mgr.api_pull == "http://box:11434/api/pull"

    def test_running_when_banner_present(self):
        with patch("utils.model_manager.requests.get", return_value=_response(text="Ollama is running")):
            assert OllamaManager().is_ollama_running()

    def test_not_running_when_another_service_answers(self):
        """Something else on port 11434 must not be mistaken for Ollama."""
        with patch("utils.model_manager.requests.get", return_value=_response(text="<html>")):
            assert not OllamaManager().is_ollama_running()

    def test_not_running_when_unreachable(self):
        with patch("utils.model_manager.requests.get", side_effect=requests.ConnectionError()):
            assert not OllamaManager().is_ollama_running()


class TestOllamaModels:

    def test_lists_installed_models_with_readable_sizes(self):
        with patch("utils.model_manager.requests.get", return_value=_response(payload=TAGS)):
            models = OllamaManager().list_installed_models()
        assert [m.name for m in models] == ["qwen3:14b", "qwen3.6:35b"]
        assert models[0].size == "8.7 GB"
        assert models[1].size == "512.0 B"
        assert all(m.installed for m in models)

    def test_list_returns_empty_on_http_error(self):
        with patch("utils.model_manager.requests.get", return_value=_response(status=500)):
            assert OllamaManager().list_installed_models() == []

    @pytest.mark.parametrize("name, expected", [
        ("qwen3:14b", True),
        ("QWEN3:14B", True),        # Ollama lowercases tags on pull
        ("qwen3.6", True),          # bare repo name matches a tagged install
        ("qwen3.6:35B", True),
        ("qwen3", True),            # bare 'qwen3' → installed 'qwen3:14b'
        ("qwen", False),            # a mere prefix of a repo name is not a match
        ("phi4", False),
    ])
    def test_is_model_installed(self, name, expected):
        with patch("utils.model_manager.requests.get", return_value=_response(payload=TAGS)):
            assert OllamaManager().is_model_installed(name) is expected

    def test_recommended_models_have_exactly_one_default(self):
        models = OllamaManager().get_recommended_models()
        assert sum(m["recommended"] for m in models) == 1
        assert all({"name", "description", "size"} <= m.keys() for m in models)

    @pytest.mark.parametrize("size, text", [
        (0, "0.0 B"),
        (1023, "1023.0 B"),
        (1024, "1.0 KB"),
        (5 * 1024**2, "5.0 MB"),
        (3 * 1024**4, "3.0 TB"),
    ])
    def test_format_size(self, size, text):
        assert OllamaManager()._format_size(size) == text


class TestOllamaPull:

    def _lines(self, *statuses):
        return [json.dumps({"status": s}).encode() for s in statuses]

    def test_success_reports_each_distinct_status(self):
        lines = self._lines("pulling manifest", "pulling manifest", "downloading", "success")
        seen = []
        with patch("utils.model_manager.requests.post", return_value=_response(lines=lines)) as post:
            ok, message = OllamaManager().pull_model("qwen3:14b", progress_callback=seen.append)
        assert ok and "qwen3:14b" in message
        assert seen == ["pulling manifest", "downloading", "success"]   # repeats collapsed
        assert post.call_args.kwargs["json"] == {"name": "qwen3:14b", "stream": True}

    def test_skips_malformed_and_blank_lines(self):
        lines = [b"", b"{not json", json.dumps({"status": "success"}).encode()]
        with patch("utils.model_manager.requests.post", return_value=_response(lines=lines)):
            ok, _ = OllamaManager().pull_model("phi4")
        assert ok

    def test_timeout_is_reported_not_raised(self):
        with patch("utils.model_manager.requests.post", side_effect=requests.exceptions.Timeout()):
            ok, message = OllamaManager().pull_model("phi4")
        assert not ok and "Timeout" in message

    def test_http_error_is_reported_not_raised(self):
        with patch("utils.model_manager.requests.post", return_value=_response(status=404)):
            ok, message = OllamaManager().pull_model("nope")
        assert not ok and message.startswith("Error")


# ── EmbeddingManager ───────────────────────

class TestEmbeddingManager:

    def test_cached_model_detected_without_loading_it(self):
        with patch("huggingface_hub.try_to_load_from_cache", return_value="/cache/config.json") as cache, \
             patch("utils.model_manager.SentenceTransformer") as st_model:
            assert EmbeddingManager().is_model_downloaded("BAAI/bge-m3")
        cache.assert_called_once_with("BAAI/bge-m3", "config.json")
        st_model.assert_not_called()

    def test_bare_names_resolve_to_sentence_transformers_org(self):
        with patch("huggingface_hub.try_to_load_from_cache", return_value="/c") as cache:
            EmbeddingManager().is_model_downloaded("all-MiniLM-L6-v2")
        cache.assert_called_once_with("sentence-transformers/all-MiniLM-L6-v2", "config.json")

    def test_falls_back_to_offline_load(self):
        with patch("huggingface_hub.try_to_load_from_cache", return_value=None), \
             patch("utils.model_manager.SentenceTransformer") as st_model:
            assert EmbeddingManager().is_model_downloaded("BAAI/bge-m3")
        assert st_model.call_args.kwargs["local_files_only"] is True

    def test_not_downloaded_when_offline_load_fails(self):
        with patch("huggingface_hub.try_to_load_from_cache", return_value=None), \
             patch("utils.model_manager.SentenceTransformer", side_effect=OSError("not cached")):
            assert not EmbeddingManager().is_model_downloaded("BAAI/bge-m3")

    def test_download_reports_dimension(self):
        model = MagicMock()
        model.get_sentence_embedding_dimension.return_value = 1024
        progress = []
        with patch("utils.model_manager.SentenceTransformer", return_value=model):
            ok, message = EmbeddingManager().download_model("BAAI/bge-m3", progress.append)
        assert ok and "1024" in message
        assert progress == ["Downloading BAAI/bge-m3..."]

    def test_download_failure_is_reported(self):
        with patch("utils.model_manager.SentenceTransformer", side_effect=RuntimeError("disk full")):
            ok, message = EmbeddingManager().download_model("BAAI/bge-m3")
        assert not ok and "disk full" in message

    def test_recommended_models_flag_install_state(self):
        mgr = EmbeddingManager()
        with patch.object(mgr, "is_model_downloaded", side_effect=lambda n: n == "BAAI/bge-m3"):
            models = mgr.get_recommended_models()
        installed = {m["name"]: m["installed"] for m in models}
        assert installed["BAAI/bge-m3"] is True
        assert installed["all-MiniLM-L6-v2"] is False
        # The class-level catalogue itself must not be mutated.
        assert "installed" not in EmbeddingManager.RECOMMENDED_MODELS[0]

    def test_get_model_info(self):
        mgr = EmbeddingManager()
        assert mgr.get_model_info("BAAI/bge-m3")["dimensions"] == 1024
        assert mgr.get_model_info("unknown/model") is None


# ── validate_models_config ─────────────────

class TestValidateModelsConfig:

    def _patched(self, running=True, llm=True, embed=True):
        return (
            patch.object(OllamaManager, "is_ollama_running", return_value=running),
            patch.object(OllamaManager, "is_model_installed", return_value=llm),
            patch.object(EmbeddingManager, "is_model_downloaded", return_value=embed),
        )

    def _run(self, **state):
        a, b, c = self._patched(**state)
        with a, b, c:
            return validate_models_config("qwen3:14b", "BAAI/bge-m3", "http://localhost:11434")

    def test_all_ready(self):
        result = self._run()
        assert result["valid"] and result["llm_ready"] and result["embedding_ready"]
        assert all(m.startswith("✅") for m in result["messages"])

    def test_stops_early_when_ollama_down(self):
        result = self._run(running=False)
        assert not result["valid"] and not result["ollama_running"]
        assert len(result["messages"]) == 1

    def test_missing_llm_invalidates(self):
        result = self._run(llm=False)
        assert not result["valid"] and result["embedding_ready"]
        assert any("qwen3:14b" in m and m.startswith("❌") for m in result["messages"])

    def test_missing_embedding_invalidates(self):
        result = self._run(embed=False)
        assert not result["valid"] and result["llm_ready"]
