"""The main window: a menu on the left and one page at a time."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QListWidget, QMainWindow, QStackedWidget, QWidget,
)

from multiverse.app.engine import Engine
from multiverse.app.learning_page import LearningPage
from multiverse.app.pages import AgentPage, HistoryPage, ProfilesPage, SettingsPage, VoicePage
from multiverse.app.parts import label


class MainWindow(QMainWindow):
    def __init__(self, engine: Engine) -> None:
        super().__init__()
        self.setWindowTitle("Multiverse")
        self.resize(1020, 760)
        self.setMinimumSize(720, 520)
        self._engine = engine
        self.agent, self.voice = AgentPage(engine), VoicePage(engine)
        self.history, self.profiles = HistoryPage(engine), ProfilesPage(engine)
        self.learning, self.settings = LearningPage(engine), SettingsPage(engine)
        self.menu, self._pages = QListWidget(objectName="menu"), QStackedWidget()
        self.menu.setFixedWidth(168)
        self.menu.setAccessibleName("Pages")
        for name, page in (
            ("Agent", self.agent), ("Voice", self.voice), ("History", self.history),
            ("Profiles", self.profiles), ("Learning", self.learning), ("Settings", self.settings),
        ):
            self.menu.addItem(name)
            self._pages.addWidget(page)
        self.menu.currentRowChanged.connect(self._open)
        middle = QWidget()
        layout = QHBoxLayout(middle)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.menu)
        layout.addWidget(self._pages, 1)
        self.setCentralWidget(middle)
        self.microphone = label()
        self.microphone.setWordWrap(False)
        self.statusBar().addPermanentWidget(self.microphone)
        self._microphone(False)

        engine.event.connect(self._event)
        engine.heard.connect(self.voice.add)
        engine.microphone.connect(self._microphone)
        engine.review.connect(self._review)
        engine.voice_state.connect(self.voice.set_state)
        engine.problem.connect(lambda text: self.statusBar().showMessage(text, 15000))
        self.menu.setCurrentRow(0)

    def show_page(self, page: QWidget) -> None:
        self.menu.setCurrentRow(self._pages.indexOf(page))

    def _open(self, number: int) -> None:
        self._pages.setCurrentIndex(number)
        self._pages.currentWidget().shown()

    def _event(self, kind: str, data: dict[str, Any]) -> None:
        self.agent.on_event(kind, data)
        self.learning.on_event(kind, data)
        if kind in ("started", "finished") and self._pages.currentWidget() is self.history:
            self.history.shown()
        if kind == "question":
            self.show_page(self.agent)
            QApplication.alert(self)  # the taskbar button blinks; the focus stays where it is

    def _review(self, text: str) -> None:
        self.voice.show_review(text)
        self.show_page(self.voice)

    def _microphone(self, on: bool) -> None:
        self.microphone.setText("● Microphone is on" if on else "Microphone is off")
        self.microphone.setProperty("role", "live" if on else "")
        self.microphone.style().polish(self.microphone)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.setEnabled(False)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self._engine.close()
        QApplication.restoreOverrideCursor()
        event.accept()
