"""Colours and spacing in one place. Follows the light or dark mode of Windows."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

_ICONS = (Path(__file__).parent / "icons").as_posix()
_LIGHT = {
    "ground": "#f4f6f8", "card": "#ffffff", "line": "#d5dbe1", "text": "#17212b",
    "quiet": "#566472", "accent": "#0b6e75", "on_accent": "#ffffff", "soft": "#dff0f0",
    "danger": "#b3261e", "ask": "#fff4d6", "ask_line": "#e2b93b", "mode": "light",
}
_DARK = {
    "ground": "#12181e", "card": "#1b232b", "line": "#33404c", "text": "#e8edf2",
    "quiet": "#a3b1be", "accent": "#5cc4c9", "on_accent": "#06282a", "soft": "#17393c",
    "danger": "#ff8a80", "ask": "#372f17", "ask_line": "#a78424", "mode": "dark",
}

_SHEET = """
* {{ font-family: "Segoe UI", "Nirmala UI"; font-size: 10pt; }}
QMainWindow, QScrollArea, #page {{ background: {ground}; border: none; }}
QLabel {{ color: {text}; background: transparent; }}
QLabel[role="title"] {{ font-size: 17pt; font-weight: 600; }}
QLabel[role="quiet"] {{ color: {quiet}; }}
QLabel[role="problem"] {{ color: {danger}; }}
QLabel[role="heading"] {{ font-weight: 600; }}
#menu {{ background: {card}; border: none; border-right: 1px solid {line}; padding: 12px 8px;
  outline: none; }}
#menu::item {{ color: {text}; padding: 9px 12px; border-radius: 6px; margin: 1px 0; }}
#menu::item:hover {{ background: {ground}; }}
#menu::item:selected {{ background: {soft}; color: {accent}; }}
QPushButton {{ background: {card}; color: {text}; border: 1px solid {line}; border-radius: 6px;
  padding: 7px 14px; }}
QPushButton:hover {{ border-color: {accent}; }}
QPushButton:focus {{ border: 2px solid {accent}; padding: 6px 13px; }}
QPushButton:disabled {{ color: {quiet}; background: {ground}; }}
QPushButton[role="main"] {{ background: {accent}; color: {on_accent}; border-color: {accent};
  font-weight: 600; }}
QPushButton[role="main"]:disabled {{ background: {line}; color: {quiet}; border-color: {line}; }}
QPushButton[role="danger"] {{ color: {danger}; }}
QPushButton[role="danger"]:disabled {{ color: {quiet}; }}
QLineEdit, QPlainTextEdit, QComboBox, QSpinBox {{ background: {card}; color: {text};
  border: 1px solid {line}; border-radius: 6px; padding: 6px 8px;
  selection-background-color: {accent}; selection-color: {on_accent}; }}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {accent}; }}
QComboBox QAbstractItemView {{ background: {card}; color: {text}; }}
QComboBox {{ padding-right: 26px; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url({icons}/arrow_{mode}.svg); width: 14px; height: 14px; }}
QCheckBox {{ color: {text}; spacing: 8px; padding: 2px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {quiet}; border-radius: 4px;
  background: {card}; }}
QCheckBox::indicator:focus, QCheckBox::indicator:hover {{ border: 2px solid {accent};
  width: 14px; height: 14px; }}
QCheckBox::indicator:checked {{ background: {accent}; border-color: {accent};
  image: url({icons}/check_{mode}.svg); }}
QTableWidget, #log {{ background: {card}; color: {text}; border: 1px solid {line};
  border-radius: 6px; gridline-color: {line}; }}
#log {{ padding: 6px; }}
#log::item {{ padding: 3px 4px; }}
QTableWidget::item {{ padding: 6px; }}
QTableWidget::item:selected {{ background: {soft}; color: {text}; }}
QHeaderView::section {{ background: {card}; color: {quiet}; border: none;
  border-bottom: 1px solid {line}; padding: 7px 6px; }}
#ask {{ background: {ask}; border: 1px solid {ask_line}; border-radius: 8px; }}
#card {{ background: {card}; border: 1px solid {line}; border-radius: 8px; }}
QStatusBar {{ background: {card}; color: {quiet}; border-top: 1px solid {line}; }}
QStatusBar QLabel {{ color: {quiet}; padding: 2px 8px; }}
QStatusBar QLabel[role="live"] {{ color: {danger}; font-weight: 600; }}
"""


def colours(app: QApplication) -> dict[str, str]:
    dark = app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    return _DARK if dark else _LIGHT


def apply_style(app: QApplication) -> None:
    app.setStyle("Fusion")
    chosen = colours(app)
    palette = QPalette()
    for role, name in (
        (QPalette.ColorRole.Window, "ground"), (QPalette.ColorRole.Base, "card"),
        (QPalette.ColorRole.Text, "text"), (QPalette.ColorRole.WindowText, "text"),
        (QPalette.ColorRole.Button, "card"), (QPalette.ColorRole.ButtonText, "text"),
        (QPalette.ColorRole.Highlight, "accent"), (QPalette.ColorRole.PlaceholderText, "quiet"),
        (QPalette.ColorRole.ToolTipBase, "card"), (QPalette.ColorRole.ToolTipText, "text"),
        (QPalette.ColorRole.HighlightedText, "on_accent"),
    ):
        palette.setColor(role, QColor(chosen[name]))
    app.setPalette(palette)
    app.setStyleSheet(_SHEET.format(**chosen, icons=_ICONS))
