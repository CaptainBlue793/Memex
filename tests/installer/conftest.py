"""Shared setup for the installer tests.

Qt runs without a screen here, and the Memex settings a developer may
have exported in their shell are cleared so they can't leak into a test.
"""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def _clean_memex_env(monkeypatch):
    monkeypatch.delenv("MEMEX_HOME", raising=False)
    monkeypatch.delenv("OLLAMA_NUM_CTX", raising=False)
