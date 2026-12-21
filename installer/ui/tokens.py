"""The installer's Qt stylesheet and checkbox tick, built from Memex's palette.

Every colour comes from utils/palette.py, in the light or dark mode the
window was opened in; tests/installer/test_theme.py fails on a colour written
here. No Qt import, so those tests run without PySide6.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from utils.palette import palette

_TICK_PATH = "M3.5 7.8l2.6 2.6 5.4-5.6"


def tick_svg(mode: str) -> str:
    """The checkbox tick, drawn in the colour text takes on an accent fill."""
    colour = palette(mode)["on-accent"]
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="15" height="15" viewBox="0 0 15 15">'
            f'<path d="{_TICK_PATH}" fill="none" stroke="{colour}" stroke-width="2" '
            'stroke-linecap="round" stroke-linejoin="round"/></svg>')


def tick_icon(mode: str) -> Path:
    """tick_svg(mode) written to a temporary file, for the stylesheet's url()."""
    path = Path(tempfile.gettempdir()) / f"memex-check-{mode}.svg"
    path.write_text(tick_svg(mode), encoding="utf-8")
    return path


def stylesheet(mode: str, sans: str = "Inter", mono: str = "Fira Code",
               check_icon: str | None = None) -> str:
    """The QSS for the whole wizard in `mode`. Widgets are picked out by objectName and dynamic properties."""
    t = palette(mode)
    tick = (f"QCheckBox::indicator:checked {{ image: url({check_icon}); }}\n" if check_icon else "")
    return tick + f"""
* {{ font-family: "{sans}"; font-size: 13px; color: {t['text']}; }}
QWidget#window {{ background: {t['bg']}; }}
QWidget#body, QStackedWidget, QStackedWidget > QWidget {{ background: {t['bg']}; }}

#rail {{ background: {t['panel']}; border-right: 1px solid {t['border']}; }}
#brand {{ color: {t['heading']}; font-weight: 600; }}
#title {{ color: {t['heading']}; }}
#step {{ color: {t['text-faint']}; font-size: 12.5px; padding: 6px 14px;
         border-left: 2px solid transparent; }}
#step[state="done"] {{ color: {t['text-dim']}; }}
#step[state="on"] {{ color: {t['accent-3']}; font-weight: 600; border-left: 2px solid {t['accent-3']};
                     background: {t['accent-tint']}; }}

#subtitle {{ color: {t['text-muted']}; }}
#muted {{ color: {t['text-muted']}; }}
#faint {{ color: {t['text-faint']}; font-size: 12px; }}
#reason {{ color: {t['busy-fg']}; }}
#error {{ color: {t['err-fg']}; }}
#mono {{ font-family: "{mono}"; font-size: 11.5px; color: {t['text-dim']}; }}
#row {{ border-bottom: 1px solid {t['border']}; }}
#rowKey {{ color: {t['text-muted']}; }}

QPushButton {{ background: {t['card']}; color: {t['text']}; border: 1px solid {t['border-strong']};
               border-radius: 8px; padding: 6px 18px; font-weight: 600; font-size: 12.5px; }}
QPushButton:hover {{ border-color: {t['accent-3']}; }}
QPushButton:disabled {{ color: {t['text-faint']}; border-color: {t['border']}; }}
QPushButton#primary {{ background: {t['accent-3']}; color: {t['on-accent']}; border-color: {t['accent-3']}; }}
QPushButton#primary:disabled {{ background: {t['track']}; color: {t['text-faint']}; border-color: {t['track']}; }}

QProgressBar {{ background: {t['track']}; border: none; border-radius: 3px; max-height: 6px; }}
QProgressBar::chunk {{ background: {t['accent-4']}; border-radius: 3px; }}

#pill {{ font-size: 11px; padding: 2px 8px; border-radius: 9px; border: 1px solid {t['border']}; }}
#pill[status="ok"] {{ background: {t['ok-bg']}; color: {t['ok-fg']}; border-color: {t['ok-edge']}; }}
#pill[status="warn"] {{ background: {t['busy-bg']}; color: {t['busy-fg']}; border-color: {t['busy-edge']}; }}
#pill[status="block"] {{ background: {t['err-bg']}; color: {t['err-fg']}; border-color: {t['err-edge']}; }}

#card {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 8px; }}
#card[selected="true"] {{ background: {t['accent-tint']}; border-color: {t['accent-edge']}; }}
#card:disabled {{ background: {t['panel']}; }}
#cardTitle {{ color: {t['heading']}; font-weight: 600; }}
#badge {{ color: {t['accent-3']}; font-size: 11px; font-weight: 600; }}

QLineEdit {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 8px;
             padding: 6px 9px; color: {t['text']}; selection-background-color: {t['accent-4']}; }}
QLineEdit:focus {{ border-color: {t['accent-3']}; }}
QLineEdit:read-only {{ color: {t['text-muted']}; }}

QCheckBox, QRadioButton {{ spacing: 8px; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 15px; height: 15px; border-radius: 4px;
    border: 1px solid {t['border-strong']}; background: {t['card']}; }}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{ background: {t['accent-3']};
    border-color: {t['accent-3']}; }}
QCheckBox:disabled {{ color: {t['text-faint']}; }}

QScrollArea {{ border: none; background: transparent; }}
QToolTip {{ background: {t['card']}; color: {t['text']}; border: 1px solid {t['border-strong']}; }}
QMessageBox {{ background: {t['panel']}; }}
"""
