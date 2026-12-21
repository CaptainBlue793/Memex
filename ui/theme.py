# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  ui/theme.py
#  Keeps Streamlit's own widgets in the same mode as Memex's CSS,
#  and draws the sidebar's System · Light · Dark switch.
#
#  How Streamlit 1.36 behaves (measured, see the Nordic theme plan's ledger):
#    • It re-sends its theme options to the page with every script run.
#    • Options set in a widget's on_change callback are in the run that the
#      click starts — so the switch applies at once, with no rerun.
#    • Options set while the script runs are only sent on the NEXT run.
#  So a change made in Windows while Memex is open is set here and shows at
#  the next interaction. Nothing ever calls st.rerun(): a rerun would drop
#  whatever the person had just typed or clicked.
# ─────────────────────────────────────────

from __future__ import annotations

import streamlit as st

from utils.appearance import preference, resolved_mode, save_preference
from utils.palette import MODES, streamlit_theme

CHOICES = ("System", "Light", "Dark")


def plan_theme(sent: str, wanted: str) -> tuple[str, bool]:
    """
    (the mode to draw Memex's CSS in, whether to set Streamlit's options).

    The CSS always follows what Streamlit was sent on this run, so Memex's
    components and Streamlit's widgets never disagree; a different wanted mode
    is set for the next run.
    """
    return sent, sent != wanted


def sent_mode() -> str:
    """The mode Streamlit's theme options hold now ("light" if unset)."""
    base = st._config.get_option("theme.base")
    return base if base in MODES else "light"


def set_streamlit_theme(mode: str) -> None:
    """
    Point Streamlit's own theme at `mode`.

    The one use of the private st._config.set_option: Streamlit 1.36 has no
    public way to change its theme while running, but it re-sends these
    options with every script run, so setting them is enough.
    """
    for name, value in streamlit_theme(mode).items():
        st._config.set_option(f"theme.{name}", value)


def prepare_theme() -> str:
    """Bring Streamlit's options in line with the wanted mode; return the mode for the CSS."""
    css_mode, set_options = plan_theme(sent_mode(), resolved_mode())
    if set_options:
        set_streamlit_theme(resolved_mode())
    return css_mode


def _on_switch() -> None:
    save_preference(st.session_state["appearance"].lower())
    set_streamlit_theme(resolved_mode())     # in a callback: applies to this run


def render_appearance_switch() -> None:
    """The sidebar's System · Light · Dark switch, starting on the saved choice."""
    st.sidebar.radio(
        "Appearance", CHOICES, horizontal=True, key="appearance",
        index=CHOICES.index(preference().capitalize()), on_change=_on_switch,
    )
