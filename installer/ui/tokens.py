"""Memex's colours for the installer, and the Qt stylesheet built from them.

TOKENS copies the `:root` colours in ui/styles.py; a test fails if they drift.
No Qt import here, so the drift tests run without PySide6.
"""
from __future__ import annotations

TOKENS: dict[str, str] = {
    "bg": "#000000",
    "panel": "#161b22",
    "card": "#1d242d",
    "track": "#29323d",
    "border": "#2e3843",
    "border-strong": "#43505f",
    "heading": "#f3f5f7",
    "text": "#dfe4e9",
    "text-dim": "#bec6ce",
    "text-muted": "#9da6b0",
    "text-faint": "#86909a",
    "accent-1": "#a7f3e6",
    "accent-3": "#2ecdb8",
    "accent-4": "#14a294",
    "accent-tint": "#0f2a28",
    "accent-edge": "#1d4a45",
    "on-accent": "#0f1215",
    "ok-bg": "#12281a",
    "ok-fg": "#62d96f",
    "ok-edge": "#204a2b",
    "busy-bg": "#2b2410",
    "busy-fg": "#f0c53f",
    "busy-edge": "#4c3d14",
    "err-bg": "#2e1616",
    "err-fg": "#ff6b6b",
    "err-edge": "#55211f",
}


def stylesheet(sans: str = "Inter", mono: str = "Fira Code", check_icon: str | None = None) -> str:
    """The QSS for the whole wizard. Widgets are picked out by objectName and dynamic properties."""
    t = TOKENS
    tick = (f"QCheckBox::indicator:checked {{ image: url({check_icon}); }}\n" if check_icon else "")
    return tick + f"""
* {{ font-family: "{sans}"; font-size: 13px; color: {t['text']}; }}
QWidget#window {{ background: {t['bg']}; }}
QWidget#body, QStackedWidget, QStackedWidget > QWidget {{ background: {t['bg']}; }}

#rail {{ background: {t['panel']}; border-right: 1px solid {t['border']}; }}
#brand {{ color: {t['heading']}; font-weight: 600; }}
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
