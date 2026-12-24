"""The five screens. They show state and send commands; the engine does the work."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QFrame, QHBoxLayout, QLineEdit, QListWidget, QPlainTextEdit, QScrollArea,
    QSpinBox, QVBoxLayout, QWidget,
)

from multiverse.api import read_token
from multiverse.app.engine import DEFAULT_PROFILE, Engine
from multiverse.app.parts import (
    SOURCE, STATUS, Page, button, confirm, fill, label, row, selected, table,
)

_REVIEW_SECONDS = 3


class ProfilesPage(Page):
    def __init__(self, engine: Engine) -> None:
        super().__init__(
            "Profiles", "Each profile is a separate browser with its own logins and cookies. "
            "Your normal browser is never used."
        )
        self._engine = engine
        self.name = QLineEdit(placeholderText="Name of a new profile, for example work")
        self.name.setAccessibleName("Name of a new profile")
        self.browser = QComboBox()
        self.browser.addItem("Chrome", "chrome")
        self.browser.addItem("Edge", "edge")
        self.create = button("Create profile", self._create, "main")
        self.name.returnPressed.connect(self._create)
        line = row(self.name, self.browser, self.create)
        line.setStretch(0, 1)
        self.body.addLayout(line)
        self.list = table("Name", "Browser", "Created", "State", wide=0)
        self.list.itemSelectionChanged.connect(self._update)
        self.body.addWidget(self.list, 1)
        self.open = button("Open browser", lambda: self._do(engine.open_profile))
        self.close_it = button("Close browser", lambda: self._do(engine.close_profile))
        self.delete = button("Delete…", self._delete, "danger")
        self.body.addLayout(row(self.open, self.close_it, None, self.delete))
        self.problem = label(role="problem")
        self.body.addWidget(self.problem)
        # The user can close a browser at any time.
        self._timer = QTimer(self, interval=2000)
        self._timer.timeout.connect(lambda: self.isVisible() and self.shown())
        self._timer.start()
        self._open: dict[str, bool] = {}
        self._update()

    def shown(self) -> None:
        self._engine.run(self._engine.profiles(), self._show)

    def _show(self, profiles: list[Any]) -> None:
        self._open = {item.name: item.is_open for item in profiles}
        fill(self.list, [
            (item.name, [item.name, item.browser.value.title(),
                         item.created_at.astimezone().strftime("%d %b %Y"),
                         "Open" if item.is_open else "Closed"])
            for item in profiles
        ])
        self._update()

    def _update(self) -> None:
        name = selected(self.list)
        is_open = self._open.get(str(name), False)
        self.open.setEnabled(name is not None and not is_open)
        self.close_it.setEnabled(name is not None and is_open)
        self.delete.setEnabled(name is not None and name != DEFAULT_PROFILE)

    def _finish(self, _: Any = None) -> None:
        self.problem.clear()
        self.shown()

    def _create(self) -> None:
        name = self.name.text().strip()
        if not name:
            self.problem.setText("Enter a name first.")
            return
        def created(_: Any) -> None:
            self.name.clear()
            self._finish()
        self._engine.run(
            self._engine.create_profile(name, self.browser.currentData()), created,
            self.problem.setText,
        )

    def _do(self, action: Any) -> None:
        name = selected(self.list)
        if name is not None:
            self._engine.run(action(name), self._finish, self.problem.setText)

    def _delete(self) -> None:
        name = selected(self.list)
        if confirm(
            self, "Delete profile",
            f"Delete the profile “{name}”? Its logins, cookies and browsing data are removed "
            "from this computer. This cannot be undone.", "Delete profile",
        ):
            self._do(self._engine.delete_profile)


class QuestionBox(QFrame):
    """What the agent needs from the user, at the top of the Agent page."""

    def __init__(self, engine: Engine) -> None:
        super().__init__(objectName="ask")
        self._engine, self.waiting = engine, []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        self.text, self.details = label(role="heading"), label()
        self.reply = QLineEdit(placeholderText="Your answer. Never type passwords here.")
        self.reply.returnPressed.connect(lambda: self._send(self.reply.text()))
        self.allow = button("Allow this once", lambda: self._send(True))
        self.refuse = button("Don’t allow", lambda: self._send(False), "main")
        self.send = button("Continue", lambda: self._send(self.reply.text()), "main")
        layout.addWidget(self.text)
        layout.addWidget(self.details)
        layout.addWidget(self.reply)
        layout.addLayout(row(self.refuse, self.allow, self.send, None))
        self.hide()

    def ask(self, question: dict[str, Any]) -> None:
        self.waiting.append(question)
        self._show()

    def answered(self, number: int) -> None:
        self.waiting = [item for item in self.waiting if item["id"] != number]
        self._show()

    def _show(self) -> None:
        self.setVisible(bool(self.waiting))
        if not self.waiting:
            return
        question = self.waiting[0]
        approval = question["kind"] == "approval"
        self.text.setText(f"May I {question['text']}?" if approval else question["text"])
        lines = [question["reason"], *question["details"]]
        if question["page_url"]:
            lines.append(f"Page: {question['page_url']}")
        self.details.setText("\n".join(line for line in lines if line))
        self.details.setVisible(approval)
        self.reply.setVisible(not approval)
        self.reply.clear()
        for item in (self.allow, self.refuse):
            item.setVisible(approval)
        self.send.setVisible(not approval)
        (self.refuse if approval else self.reply).setFocus()

    def _send(self, answer: bool | str) -> None:
        if self.waiting:
            self._engine.run(self._engine.answer(self.waiting[0]["id"], answer))


class AgentPage(Page):
    def __init__(self, engine: Engine) -> None:
        super().__init__(
            "Agent", "Say what you want in English, Hindi or Hinglish. You are always asked "
            "before anything is sent, bought or deleted."
        )
        self._engine = engine
        self.goal = QPlainTextEdit(placeholderText="For example: find the cheapest desk lamp")
        self.goal.setAccessibleName("What should be done")
        self.goal.setTabChangesFocus(True)
        self.goal.setFixedHeight(76)
        self.body.addWidget(self.goal)
        self.url = QLineEdit(placeholderText="Start page, for example https://example.com (optional)")
        self.url.setAccessibleName("Start page")
        self.profile = QComboBox()
        self.profile.setAccessibleName("Profile")
        self.profile.currentTextChanged.connect(self._choose)
        self.start = button("Start", self._start, "main")
        line = row(self.url, self.profile, self.start)
        line.setStretch(0, 1)
        self.body.addLayout(line)
        QShortcut(QKeySequence("Ctrl+Return"), self.goal, self._start)
        self.question = QuestionBox(engine)
        self.body.addWidget(self.question)
        self.judge = QFrame(objectName="card")
        inside = QHBoxLayout(self.judge)
        inside.setContentsMargins(16, 10, 16, 10)
        inside.addWidget(label("Was this correct?", "heading"), 1)
        for text, correct in (("Yes", True), ("No", False), ("Don’t keep", None)):
            inside.addWidget(button(text, lambda answer=correct: self._judge(answer)))
        self.judge.hide()
        self._judged = 0
        self.body.addWidget(self.judge)
        self.log = QListWidget(objectName="log")
        self.log.setWordWrap(True)
        self.log.setAccessibleName("Steps")
        self.body.addWidget(self.log, 1)
        self.state = label("Nothing is running.", "quiet")
        self.pause = button("Pause", self._pause)
        self.stop = button("Stop", engine.stop_now, "danger")
        line = row(self.state, self.pause, self.stop)
        line.setStretch(0, 1)
        self.body.addLayout(line)
        self._paused = False
        self._running(False)

    def shown(self) -> None:
        self._engine.run(self._engine.profiles(), self._show_profiles)

    def _show_profiles(self, profiles: list[Any]) -> None:
        names = [item.name for item in profiles]
        if names != [self.profile.itemText(i) for i in range(self.profile.count())]:
            self.profile.blockSignals(True)
            self.profile.clear()
            self.profile.addItems(names)
            if self._engine.profile not in names:
                self._engine.profile = DEFAULT_PROFILE
            self.profile.setCurrentText(self._engine.profile)
            self.profile.blockSignals(False)

    def _choose(self, name: str) -> None:
        self._engine.profile = name

    def _running(self, running: bool) -> None:
        self.start.setEnabled(not running)
        self.pause.setEnabled(running)
        self.stop.setEnabled(running)
        self._set_paused(False)

    def _set_paused(self, paused: bool) -> None:
        self._paused = paused
        self.pause.setText("Continue" if paused else "Pause")

    def _start(self) -> None:
        if not self.start.isEnabled():
            return
        goal, url = self.goal.toPlainText().strip(), self.url.text().strip()
        if not goal:
            self.state.setText("Write what should be done first.")
            self.goal.setFocus()
            return
        if url and "://" not in url:
            url = f"https://{url}"
        self.start.setEnabled(False)

        def failed(problem: str) -> None:
            self.start.setEnabled(True)
            self.state.setText(problem)

        self._engine.run(
            self._engine.start_task(goal, self.profile.currentText(), url), None, failed
        )

    def _judge(self, correct: bool | None) -> None:
        self.judge.hide()
        self._engine.run(self._engine.judge(self._judged, correct))

    def _pause(self) -> None:
        self._engine.run(self._engine.resume() if self._paused else self._engine.pause())

    def on_event(self, kind: str, data: dict[str, Any]) -> None:
        if kind == "started":
            self.log.clear()
            self.judge.hide()
            who = SOURCE.get(data["source"], data["source"])
            self.log.addItem(f"{who}: {data['goal']}")
            self._running(True)
            self.state.setText("Working. The first step can take a while if the model is loading.")
        elif kind == "step":
            mark = "✓" if data["success"] else "✗"
            mouse = "  (real mouse)" if data["method_used"] == "vision" else ""
            tool = data["tool"].replace("_", " ")
            self.log.addItem(f"{data['number']}. {tool}{mouse}  {mark}  {data['outcome'][:300]}")
            self.log.scrollToBottom()
            self.state.setText(f"Working. {data['number']} steps so far.")
        elif kind == "question":
            self.question.ask(data)
        elif kind == "answered":
            self.question.answered(data["id"])
        elif kind in ("paused", "resumed"):
            self._set_paused(kind == "paused")
            self.state.setText("Paused." if kind == "paused" else "Working.")
        elif kind == "finished":
            self._running(False)
            self._judged = data["task_id"]
            self.judge.setVisible(data["judge"])
            self.state.setText(f"{STATUS.get(data['status'], data['status'])}. {data['answer']}")


class VoicePage(Page):
    def __init__(self, engine: Engine) -> None:
        super().__init__(
            "Voice", "Everything is recognised on this computer. Sound is not saved unless you "
            "turn that on in the settings."
        )
        self._engine = engine
        self.state = label("Voice is off.", "heading")
        self.switch = button("Turn voice on", self._switch, "main")
        self.talk = button("Talk", engine.talk)
        self.body.addLayout(row(self.switch, self.talk, None))
        self.body.addWidget(self.state)
        self.help = label(role="quiet")
        self.body.addWidget(self.help)

        self.review = QFrame(objectName="ask")
        inside = QVBoxLayout(self.review)
        inside.setContentsMargins(16, 12, 16, 12)
        inside.addWidget(label("I understood this. Correct it if it is wrong.", "heading"))
        self.text = QLineEdit()
        self.text.setAccessibleName("Recognised text")
        self.text.textEdited.connect(lambda _: self._hold())
        self.text.cursorPositionChanged.connect(lambda *_: self.text.hasFocus() and self._hold())
        self.text.returnPressed.connect(self._go)
        self.go = button("Start", self._go, "main")
        self.cancel = button("Cancel", lambda: self._answer(None))
        inside.addWidget(self.text)
        inside.addLayout(row(self.go, self.cancel, None))
        self.review.hide()
        self.body.addWidget(self.review)
        self._left = 0
        self._timer = QTimer(self, interval=1000)
        self._timer.timeout.connect(self._count)

        self.log = QListWidget(objectName="log")
        self.log.setWordWrap(True)
        self.log.setAccessibleName("Conversation")
        self.body.addWidget(self.log, 1)
        self.set_state("off")

    def shown(self) -> None:
        settings = self._engine.preferences
        wake = f" You can also say “{settings.wake_word}”." if settings.wake_word else ""
        self.help.setText(
            f"Press {settings.push_to_talk} in any program and speak.{wake} During a spoken task, "
            "say stop, pause, continue, go back or repeat (रुको, एक मिनट, आगे बढ़ो, वापस जाओ, "
            "फिर से बोलो). Never say passwords."
        )

    def _switch(self) -> None:
        turn_on = self._state == "off"
        self._engine.run(
            self._engine.voice_on() if turn_on else self._engine.voice_off(), None, self._failed
        )

    def _failed(self, problem: str) -> None:
        self.state.setText(problem)

    def set_state(self, state: str) -> None:
        self._state = state
        self.state.setText({
            "off": "Voice is off.", "loading": "Loading the speech models. This takes some seconds.",
            "ready": "Ready. The microphone is off until you press the hotkey."
            if not self._engine.preferences.wake_word else "Ready. Listening for the wake word.",
            "listening": "Listening. Speak now.",
        }[state])
        self.switch.setText("Turn voice on" if state == "off" else "Turn voice off")
        self.switch.setEnabled(state != "loading")
        self.talk.setEnabled(state == "ready")
        if state in ("off", "ready"):
            self._timer.stop()
            self.review.hide()

    def add(self, who: str, text: str) -> None:
        self.log.addItem(f"{'You' if who == 'user' else 'Multiverse'}: {text}")
        self.log.scrollToBottom()

    def show_review(self, text: str) -> None:
        self.text.setText(text)
        self.review.show()
        self._left = _REVIEW_SECONDS
        self.go.setText(f"Start ({self._left})")
        self._timer.start()

    def _hold(self) -> None:
        """The user is correcting the text, so it no longer starts by itself."""
        self._timer.stop()
        self.go.setText("Start")

    def _count(self) -> None:
        self._left -= 1
        self.go.setText(f"Start ({self._left})")
        if self._left <= 0:
            self._go()

    def _go(self) -> None:
        self._answer(self.text.text())

    def _answer(self, text: str | None) -> None:
        self._timer.stop()
        self.review.hide()
        self._engine.run(self._engine.corrected(text))


class HistoryPage(Page):
    def __init__(self, engine: Engine) -> None:
        super().__init__(
            "History", "Every task from the app, from voice and from other programs. "
            "Passwords and card numbers are masked."
        )
        self._engine = engine
        self.list = table("When", "From", "Task", "Result", wide=2)
        self.list.itemSelectionChanged.connect(self._details)
        self.body.addWidget(self.list, 3)
        self.answer = label()
        self.body.addWidget(self.answer)
        self.steps = QListWidget(objectName="log")
        self.steps.setWordWrap(True)
        self.steps.setAccessibleName("Steps of the selected task")
        self.body.addWidget(self.steps, 2)
        self.delete = button("Delete this task", self._delete, "danger")
        self.clear = button("Delete all…", self._clear, "danger")
        self.body.addLayout(row(self.delete, None, self.clear))

    def shown(self) -> None:
        tasks = self._engine.history.list()
        fill(self.list, [
            (task.id, [task.started[:16], SOURCE.get(task.source, task.source), task.goal,
                       STATUS.get(task.status, task.status)])
            for task in tasks
        ])
        self.clear.setEnabled(bool(tasks))
        if tasks and selected(self.list) is None:
            self.list.selectRow(0)
        self._details()

    def _details(self) -> None:
        number = selected(self.list)
        task = self._engine.history.get(number) if number is not None else None
        self.delete.setEnabled(task is not None and task.status != "running")
        self.steps.clear()
        self.answer.setText(
            f"{task.goal}\n{task.answer}".strip() if task else "No task has run yet."
        )
        for step in self._engine.history.steps(task.id) if task else ():
            mark = "✓" if step["success"] else "✗"
            tool = step["tool"].replace("_", " ")
            self.steps.addItem(f"{step['number']}. {tool}  {mark}  {step['outcome'][:300]}")

    def _delete(self) -> None:
        self._engine.history.delete(selected(self.list))
        self.shown()

    def _clear(self) -> None:
        if self._engine.service.current is not None:
            self.answer.setText("A task is running. Stop it before you delete the history.")
        elif confirm(
            self, "Delete history", "Delete the whole history? This cannot be undone.",
            "Delete all",
        ):
            self._engine.history.delete()
            self.shown()


class SettingsPage(Page):
    def __init__(self, engine: Engine) -> None:
        super().__init__("Settings", "Everything stays on this computer.")
        self._engine = engine
        inside = QWidget(objectName="page")
        form = QFormLayout(inside)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        form.setContentsMargins(0, 0, 14, 0)
        form.setHorizontalSpacing(22)
        form.setVerticalSpacing(9)
        self.fields: dict[str, QWidget] = {}

        def text(name: str, title: str, hint: str = "") -> None:
            self._add(form, name, title, QLineEdit(placeholderText=hint))

        def number(name: str, title: str, low: int, high: int, unit: str = "") -> None:
            field = QSpinBox(minimum=low, maximum=high, suffix=unit)
            field.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            field.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            field.wheelEvent = lambda event: event.ignore()  # scrolling must not change it
            self._add(form, name, title, field)

        def tick(name: str, title: str) -> None:
            self.fields[name] = field = QCheckBox(title)
            form.addRow("", field)

        form.addRow(label("Agent", "heading"))
        text("model", "Model")
        text("model_url", "Model server")
        number("max_steps", "Longest task", 1, 100, " steps")
        number("max_seconds", "Time limit", 10, 3600, " seconds")
        tick("use_vision", "Use the real mouse if a normal click fails")
        text("stop_hotkey", "Emergency stop")
        form.addRow(label("Voice", "heading"))
        text("push_to_talk", "Push-to-talk")
        text("wake_word", "Wake word", "Off. With a wake word the microphone is always on.")
        tick("speak", "Speak answers aloud")
        tick("headset", "I use a headset, so anything I say interrupts the voice")
        tick("save_audio", "Save recordings of my voice on this computer")
        form.addRow(label("Other programs", "heading"))
        tick("api_enabled", "Allow other programs on this computer, such as Worktown")
        number("api_port", "Port", 1024, 65535)
        self.copy = button("Copy secret token", self._copy)
        form.addRow("", self.copy)
        area = QScrollArea(widgetResizable=True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidget(inside)
        self.body.addWidget(area, 1)
        self.result = label()
        self.save = button("Save", self._save, "main")
        line = row(self.save, self.result)
        line.setStretch(1, 1)
        self.body.addLayout(line)
        self._show()

    def _add(self, form: QFormLayout, name: str, title: str, field: QWidget) -> None:
        self.fields[name] = field
        field.setAccessibleName(title)
        form.addRow(title, field)

    def shown(self) -> None:
        self.result.clear()
        self._show()

    def _show(self) -> None:
        for name, field in self.fields.items():
            value = getattr(self._engine.preferences, name)
            if isinstance(field, QCheckBox):
                field.setChecked(value)
            elif isinstance(field, QSpinBox):
                field.setValue(value)
            else:
                field.setText(value)

    def _save(self) -> None:
        values: dict[str, Any] = {}
        for name, field in self.fields.items():
            if isinstance(field, QCheckBox):
                values[name] = field.isChecked()
            elif isinstance(field, QSpinBox):
                values[name] = field.value()
            else:
                values[name] = field.text().strip()
        try:
            preferences = replace(self._engine.preferences, **values)
        except ValueError as error:
            self.result.setText(str(error))
            return
        self._engine.run(
            self._engine.apply(preferences),
            lambda _: self.result.setText("Saved. It counts from the next task."),
            self.result.setText,
        )

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(read_token())
        self.result.setText("Copied. A program with this token can control your browser.")
