"""Small building blocks shared by the pages."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

STATUS = {
    "running": "Running", "done": "Done", "failed": "Not possible",
    "not_approved": "You said no", "needs_user": "Needs you", "stopped": "Stopped",
    "step_limit": "Too many steps", "time_limit": "Out of time", "repeating": "Got stuck",
    "error": "Problem", "interrupted": "Interrupted",
}
SOURCE = {"app": "App", "voice": "Voice", "worktown": "Worktown"}


def label(text: str = "", role: str = "") -> QLabel:
    """Text is always shown as plain text, because it can come from a web page."""
    made = QLabel(text)
    made.setTextFormat(Qt.TextFormat.PlainText)
    made.setWordWrap(True)
    if role:
        made.setProperty("role", role)
    return made


def button(text: str, action: Callable[[], object], role: str = "") -> QPushButton:
    made = QPushButton(text)
    made.setCursor(Qt.CursorShape.PointingHandCursor)
    made.clicked.connect(lambda: action())
    if role:
        made.setProperty("role", role)
    return made


def row(*items: QWidget | None) -> QHBoxLayout:
    """Widgets side by side. None is a stretching gap."""
    line = QHBoxLayout()
    line.setSpacing(8)
    for item in items:
        if item is None:
            line.addStretch(1)
        else:
            line.addWidget(item)
    return line


def table(*titles: str, wide: int) -> QTableWidget:
    made = QTableWidget(0, len(titles))
    made.setHorizontalHeaderLabels(titles)
    made.verticalHeader().hide()
    made.setShowGrid(False)
    made.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    made.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    made.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    header = made.horizontalHeader()
    header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    header.setHighlightSections(False)
    header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    header.setSectionResizeMode(wide, QHeaderView.ResizeMode.Stretch)
    return made


def fill(target: QTableWidget, rows: list[tuple[object, list[str]]]) -> None:
    """Each row has a key, which selected() returns, and its texts."""
    before = selected(target)
    target.setRowCount(len(rows))
    for number, (key, texts) in enumerate(rows):
        for column, text in enumerate(texts):
            item = QTableWidgetItem(text)
            item.setToolTip(text if len(text) > 40 else "")
            item.setData(Qt.ItemDataRole.UserRole, key)
            target.setItem(number, column, item)
    keys = [key for key, _ in rows]
    if before in keys:
        target.selectRow(keys.index(before))
    else:
        target.clearSelection()


def selected(source: QTableWidget) -> object | None:
    items = source.selectedItems()
    return items[0].data(Qt.ItemDataRole.UserRole) if items else None


def confirm(parent: QWidget, title: str, text: str, action: str) -> bool:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Warning)
    box.setWindowTitle(title)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(text)
    yes = box.addButton(action, QMessageBox.ButtonRole.DestructiveRole)
    box.setDefaultButton(box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole))
    box.exec()
    return box.clickedButton() is yes


class Page(QWidget):
    def __init__(self, title: str, about: str) -> None:
        super().__init__()
        self.setObjectName("page")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(28, 24, 28, 20)
        self.body.setSpacing(12)
        self.body.addWidget(label(title, "title"))
        self.body.addWidget(label(about, "quiet"))

    def shown(self) -> None:
        """Called each time the page is opened."""
