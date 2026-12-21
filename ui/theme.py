# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  ui/theme.py
#  Keeps Streamlit's own widgets in the same mode as Memex's CSS,
#  and draws the sidebar's System · Light · Dark switch.
#
#  How Streamlit 1.36 behaves (its app_session.py / script_runner.py):
#    • It sends its theme options with every script run, in the new-session
#      message built at SCRIPT_STARTED — BEFORE widget callbacks run.
#    • So options set in a callback or while the script runs reach the page
#      only on the NEXT run.
#  Hence two paths:
#    • The switch: its callback saves the choice and sets a flag; that run
#      draws the CSS in the mode it was sent, sets the options, and reruns
#      once AT ITS END (finish_theme), so the new theme is sent. At the
#      end, because Streamlit forgets the state of any widget not drawn
#      before a rerun: rerunning at the top would reset the
#      Chat/Analytics view and the search filters. Safe: the only input on
#      that run was the switch, and a radio keeps its value.
#    • A change made in Windows while Memex is open: set the options, no
#      rerun (that run may carry a question or a click a rerun would drop),
#      and it shows at the next interaction. Until then the CSS stays in the
#      mode Streamlit was sent, so the two never disagree.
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


def _take_switch_flag() -> bool:
    """Whether the switch was used on this run (and forget it)."""
    return bool(st.session_state.pop("appearance_changed", False))


def prepare_theme() -> str:
    """
    Start of a run: bring Streamlit's options in line with the wanted mode and
    return the mode for the CSS. Never reruns (see the header).
    """
    wanted = resolved_mode()
    css_mode, set_options = plan_theme(sent_mode(), wanted)
    if set_options:
        set_streamlit_theme(wanted)
    return css_mode


def finish_theme() -> None:
    """End of a run: if the switch was used, rerun once so the new theme is sent."""
    if _take_switch_flag():
        st.rerun()


def _on_switch() -> None:
    # Only save and flag. The options are set by prepare_theme on this run,
    # which still draws the CSS in the mode Streamlit was sent; setting them
    # here would make that run's CSS lead the widgets by a mode.
    save_preference(st.session_state["appearance"].lower())
    st.session_state["appearance_changed"] = True


def render_appearance_switch() -> None:
    """The sidebar's System · Light · Dark switch, starting on the saved choice."""
    st.sidebar.radio(
        "Appearance", CHOICES, horizontal=True, key="appearance",
        index=CHOICES.index(preference().capitalize()), on_change=_on_switch,
    )
