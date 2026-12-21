# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_paths.py
#  Where data and settings live: today's project-root
#  paths when MEMEX_HOME is unset, the data folder the
#  installer chose when it is set.
# ─────────────────────────────────────────

from pathlib import Path

from storage.manifest import Manifest
from storage.vector_store import VectorStore
from ui import model_setup
from utils import paths


def test_unset_home_keeps_todays_paths(monkeypatch):
    monkeypatch.delenv("MEMEX_HOME", raising=False)
    assert paths.memex_home() is None
    assert paths.data_path("data/chroma") == Path("data/chroma")
    assert paths.env_file() == paths.PROJECT_ROOT / ".env"


def test_empty_home_counts_as_unset(monkeypatch):
    monkeypatch.setenv("MEMEX_HOME", "")
    assert paths.memex_home() is None


def test_home_replaces_the_data_prefix(monkeypatch, tmp_path):
    monkeypatch.setenv("MEMEX_HOME", str(tmp_path))
    assert paths.data_path("data/chroma") == tmp_path / "chroma"
    assert paths.data_path("data/manifest.db") == tmp_path / "manifest.db"
    assert paths.data_path("logs/x.log") == tmp_path / "logs" / "x.log"
    assert paths.env_file() == tmp_path / ".env"


def test_absolute_paths_are_left_alone(monkeypatch, tmp_path):
    monkeypatch.setenv("MEMEX_HOME", str(tmp_path))
    p = tmp_path.parent / "elsewhere.db"
    assert paths.data_path(p) == p


def test_memex_home_with_spaces_is_created(monkeypatch, tmp_path):
    home = tmp_path / "My Memex Data"          # does not exist yet
    monkeypatch.setenv("MEMEX_HOME", str(home))
    store = VectorStore()
    assert store.chroma_dir == home / "chroma" and store.chroma_dir.is_dir()
    assert Manifest().db_path.parent == home


def test_model_choice_is_saved_to_the_home_env(monkeypatch, tmp_path):
    monkeypatch.setenv("MEMEX_HOME", str(tmp_path))
    # save_model_config sets these in os.environ; monkeypatch restores them.
    monkeypatch.setenv("OLLAMA_MODEL", "x")
    monkeypatch.setenv("EMBED_MODEL", "x")
    model_setup.save_model_config("qwen3:8b", "BAAI/bge-m3")
    text = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "OLLAMA_MODEL=qwen3:8b" in text and "EMBED_MODEL=BAAI/bge-m3" in text


def test_load_env_reads_the_home_env(monkeypatch, tmp_path):
    monkeypatch.setenv("MEMEX_HOME", str(tmp_path))
    monkeypatch.delenv("MEMEX_TEST_VALUE", raising=False)
    (tmp_path / ".env").write_text("MEMEX_TEST_VALUE=from-home\n", encoding="utf-8")
    paths.load_env()
    import os
    try:
        assert os.environ["MEMEX_TEST_VALUE"] == "from-home"
    finally:
        os.environ.pop("MEMEX_TEST_VALUE", None)


def test_data_dirs_are_created_under_home(monkeypatch, tmp_path):
    import main
    monkeypatch.setenv("MEMEX_HOME", str(tmp_path))
    main.check_data_dirs()
    assert (tmp_path / "chroma").is_dir() and (tmp_path / "chunks").is_dir()


def test_save_env_keeps_other_lines(monkeypatch, tmp_path):
    monkeypatch.setenv("MEMEX_HOME", str(tmp_path))
    monkeypatch.setenv("OLLAMA_MODEL", "a")        # restored afterwards by monkeypatch
    monkeypatch.setenv("MEMEX_THEME", "system")
    (tmp_path / ".env").write_text("# note\nOLLAMA_MODEL=a\nX=1\n", encoding="utf-8")
    paths.save_env({"OLLAMA_MODEL": "b", "MEMEX_THEME": "dark"})
    assert (tmp_path / ".env").read_text(encoding="utf-8") == \
        "# note\nOLLAMA_MODEL=b\nX=1\nMEMEX_THEME=dark\n"
    import os
    assert os.environ["MEMEX_THEME"] == "dark" and os.environ["OLLAMA_MODEL"] == "b"


def test_save_env_creates_the_file_and_folder(monkeypatch, tmp_path):
    home = tmp_path / "missing" / "data"           # neither folder exists yet
    monkeypatch.setenv("MEMEX_HOME", str(home))
    monkeypatch.setenv("MEMEX_THEME", "system")
    paths.save_env({"MEMEX_THEME": "light"})
    assert (home / ".env").read_text(encoding="utf-8") == "MEMEX_THEME=light\n"


def test_update_env_text_replaces_the_first_and_drops_repeats():
    old = "A=1\n# keep\nexport A=2\nB=3\n"
    assert paths.update_env_text(old, {"A": "9"}) == "A=9\n# keep\nB=3\n"
