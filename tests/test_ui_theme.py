# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  tests/test_ui_theme.py
#  Streamlit's own widgets follow the mode: what to set,
#  when, and which mode the page's CSS should use.
# ─────────────────────────────────────────

import pytest
import streamlit as st

from ui import theme
from utils.palette import streamlit_theme


@pytest.fixture
def restore_theme_options():
    """set_option changes Streamlit's process-wide config: put it back afterwards."""
    saved = {k: st._config.get_option(f"theme.{k}") for k in streamlit_theme("light")}
    yield
    for k, v in saved.items():
        st._config.set_option(f"theme.{k}", v)


@pytest.mark.parametrize("sent, wanted, expected", [
    ("light", "light", ("light", False)),
    ("dark", "dark", ("dark", False)),
    # Windows changed while Memex was open: set the options for the next run,
    # but this run keeps the CSS Streamlit was actually sent.
    ("light", "dark", ("light", True)),
    ("dark", "light", ("dark", True)),
])
def test_plan_theme(sent, wanted, expected):
    assert theme.plan_theme(sent, wanted) == expected


def test_sent_mode_reads_the_option(monkeypatch):
    for value, expected in (("dark", "dark"), ("light", "light"), (None, "light"), ("x", "light")):
        monkeypatch.setattr(st._config, "get_option", lambda name, v=value: v)
        assert theme.sent_mode() == expected


def test_set_streamlit_theme_sets_every_option(restore_theme_options):
    theme.set_streamlit_theme("dark")
    for k, v in streamlit_theme("dark").items():
        assert st._config.get_option(f"theme.{k}") == v
    assert theme.sent_mode() == "dark"


def test_prepare_theme_never_reruns(monkeypatch, restore_theme_options):
    # A rerun here, before the page's widgets are drawn, would make Streamlit
    # forget their state; and on a Windows change it would drop the input.
    theme.set_streamlit_theme("light")
    monkeypatch.setattr(theme, "resolved_mode", lambda: "dark")
    monkeypatch.setattr(st, "rerun", lambda: pytest.fail("prepare_theme must not rerun"))
    assert theme.prepare_theme() == "light"          # CSS matches what was sent this run
    assert theme.sent_mode() == "dark"               # the next run is sent dark


class _Rerun(Exception):
    pass


def test_finish_theme_reruns_only_after_the_switch(monkeypatch):
    def rerun():
        raise _Rerun()
    monkeypatch.setattr(st, "rerun", rerun)
    monkeypatch.setattr(theme, "_take_switch_flag", lambda: False)
    theme.finish_theme()                             # nothing happens
    monkeypatch.setattr(theme, "_take_switch_flag", lambda: True)
    with pytest.raises(_Rerun):
        theme.finish_theme()
