# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_network.py
#  Memex has no login and can read back anything
#  in the index, so the UI must only be reachable
#  from the machine it runs on.
# ─────────────────────────────────────────

import importlib
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_ui_only_listens_on_this_machine():
    """Unset, Streamlit listens on every network interface."""
    # A fresh process: Streamlit caches its config, and reads the project's
    # .streamlit/config.toml only when started from the project root.
    result = subprocess.run(
        [sys.executable, "-c",
         "import streamlit.config as c; print(c.get_option('server.address'))"],
        cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=60,
    )
    assert result.stdout.strip() == "localhost"


def test_launcher_starts_the_ui_from_the_project_root(tmp_path, monkeypatch):
    """Started elsewhere, Streamlit would miss the config that keeps it local."""
    # main.py configures file logging on import; keep that out of the test run.
    with patch("utils.logger.setup_logger"):
        main = importlib.import_module("main")
    monkeypatch.chdir(tmp_path)
    with patch.object(main.subprocess, "Popen") as popen:
        main.launch_streamlit()
    assert Path(popen.call_args.kwargs["cwd"]) == PROJECT_ROOT
