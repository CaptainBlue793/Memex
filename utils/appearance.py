# ─────────────────────────────────────────
#  Memex — Personal AI Second Brain
#  utils/appearance.py
#  Light or dark. The person's choice from the sidebar switch
#  (MEMEX_THEME in the .env) wins; "system" follows the operating
#  system's setting; anything unreadable falls back to light.
#
#  Standard library only (plus utils.paths): the installer imports it.
# ─────────────────────────────────────────

from __future__ import annotations

import os
import subprocess
import sys

PREFERENCES = ("system", "light", "dark")

_PERSONALIZE = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
_GSETTINGS = ["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"]


def system_mode() -> str:
    """The operating system's light/dark setting: "light" or "dark"."""
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PERSONALIZE) as key:
                value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return "dark" if value == 0 else "light"
        except OSError:              # no such key or value: older Windows
            return "light"
    if sys.platform.startswith("linux"):
        try:
            done = subprocess.run(_GSETTINGS, capture_output=True, text=True, timeout=2)
        except (OSError, subprocess.SubprocessError):   # no gsettings, or it hung
            return "light"
        return "dark" if "prefer-dark" in (done.stdout or "") else "light"
    return "light"


def preference() -> str:
    """The saved choice: "system", "light" or "dark". Anything else counts as "system"."""
    value = os.environ.get("MEMEX_THEME", "").strip().lower()
    return value if value in PREFERENCES else "system"


def save_preference(value: str) -> None:
    """Remember the choice in the .env (and this process's environment)."""
    if value not in PREFERENCES:
        raise ValueError(f"Unknown appearance {value!r}: expected one of {PREFERENCES}")
    from utils.paths import save_env
    save_env({"MEMEX_THEME": value})


def resolved_mode() -> str:
    """The mode to show now: the saved choice, or the system's for "system"."""
    choice = preference()
    return system_mode() if choice == "system" else choice
