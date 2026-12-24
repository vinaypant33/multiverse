"""The Learning screen: collected examples, demonstrations and new models."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QFrame, QLabel, QLineEdit, QListWidget, QVBoxLayout

from multiverse.app.engine import Engine
from multiverse.app.parts import Page, button, confirm, fill, label, row, selected, table


def _card(title: str) -> tuple[QFrame, QVBoxLayout, QLabel]:
    frame = QFrame(objectName="card")
    inside = QVBoxLayout(frame)
    inside.setContentsMargins(16, 12, 16, 12)
    text = label(role="quiet")
    inside.addWidget(label(title, "heading"))
    inside.addWidget(text)
    return frame, inside, text


class LearningPage(Page):
    def __init__(self, engine: Engine) -> None:
        super().__init__(
            "Learning", "Examples stay on this computer. Passwords, card numbers, email addresses "
            "and phone numbers are masked. Names and other page text are kept as they are."
        )
        self._engine = engine
        self.switch = button("", self._switch, "main")
        self.about = label()
        line = row(self.switch, self.about)
        line.setStretch(1, 1)
        self.body.addLayout(line)

        self.list = table("When", "Kind", "Goal", "Correct", "Steps", wide=2)
        self.list.itemSelectionChanged.connect(self._details)
        self.body.addWidget(self.list, 2)
        self.steps = QListWidget(objectName="log")
        self.steps.setWordWrap(True)
        self.steps.setAccessibleName("Steps of the selected example")
        self.body.addWidget(self.steps, 1)
        self.delete = button("Delete example", self._delete, "danger")
        self.clear = button("Delete all…", self._clear, "danger")
        self.export = button("Export training data", self._export)
        self.body.addLayout(row(self.export, None, self.delete, self.clear))

        frame, inside, self.demo_text = _card("Show how it is done")
        self.goal = QLineEdit(placeholderText="The task you will do, for example: order a green mug")
        self.goal.setAccessibleName("Task to demonstrate")
        self.url = QLineEdit(placeholderText="Start page (optional)")
        self.url.setAccessibleName("Start page of the demonstration")
        self.record = button("Record", self._record)
        self.keep = button("Finish and keep", self._keep, "main")
        self.drop = button("Throw away", lambda: self._finish(None))
        line = row(self.goal, self.url, self.record, self.keep, self.drop)
        line.setStretch(0, 2)
        line.setStretch(1, 1)
        inside.addLayout(line)
        self.body.addWidget(frame)

        frame, inside, self.model_text = _card("Model")
        self.candidate = QLineEdit(placeholderText="Name of a new model in LM Studio")
        self.candidate.setAccessibleName("New model")
        self.compare = button("Test and switch if better", self._compare)
        self.stop = button("Stop test", engine.stop_now)
        self.back = button("Go back", self._back)
        line = row(self.candidate, self.compare, self.stop, self.back)
        line.setStretch(0, 1)
        inside.addLayout(line)
        self.body.addWidget(frame)
        self.result = label()
        self.body.addWidget(self.result)
        self._set_recording(False)
        self.stop.hide()

    def shown(self) -> None:
        learns = self._engine.preferences.learn
        examples = self._engine.learning.list()
        good = sum(item.correct for item in examples)
        self.switch.setText("Turn learning off" if learns else "Turn learning on")
        self.about.setText(
            f"After each task you are asked whether it was correct. {good} correct and "
            f"{len(examples) - good} wrong examples so far."
            if learns else "Learning is off. Nothing new is collected."
        )
        fill(self.list, [
            (item.id, [item.created[:16], item.kind.title(), item.goal,
                       "Yes" if item.correct else "No", str(len(item.steps))])
            for item in examples
        ])
        self.clear.setEnabled(bool(examples))
        self.export.setEnabled(good > 0)
        if not self._recording:
            self.record.setEnabled(learns)
        self._show_model()
        self._details()

    def _show_model(self) -> None:
        previous = self._engine.releases.previous
        self.model_text.setText(
            f"In use: {self._engine.preferences.model}. A new model is used only if it passes "
            "more of the 50 fixed tasks. The test takes about 40 minutes."
        )
        self.back.setText(f"Go back to {previous}" if previous else "Go back")
        self.back.setEnabled(previous is not None)

    def _switch(self) -> None:
        self._engine.run(
            self._engine.set_learning(not self._engine.preferences.learn),
            lambda _: self.shown(), self.result.setText,
        )

    def _details(self) -> None:
        number = selected(self.list)
        example = self._engine.learning.get(number) if number is not None else None
        self.delete.setEnabled(example is not None)
        self.steps.clear()
        for place, step in enumerate(example.steps if example else (), 1):
            values = ", ".join(f"{key}: {value}" for key, value in step["arguments"].items())
            self.steps.addItem(f"{place}. {step['tool'].replace('_', ' ')}  {values}"[:300])

    def _delete(self) -> None:
        self._engine.learning.delete([selected(self.list)])
        self.shown()

    def _clear(self) -> None:
        if confirm(
            self, "Delete examples", "Delete all examples? This cannot be undone.", "Delete all"
        ):
            self._engine.learning.delete()
            self.shown()

    def _export(self) -> None:
        self._engine.run(
            self._engine.export_training(),
            lambda done: self.result.setText(
                f"Saved {done.train} steps to train with and {done.check} to check with in "
                f"{done.folder}"
            ),
            self.result.setText,
        )

    # Demonstrations

    def _set_recording(self, recording: bool) -> None:
        self._recording = recording
        self.record.setVisible(not recording)
        self.url.setVisible(not recording)
        for item in (self.keep, self.drop):
            item.setVisible(recording)
        self.demo_text.setText(
            "Recording. Do the task slowly in the browser that opened. Passwords are not "
            "recorded. Then write the answer or result here and finish."
            if recording else "Do a task yourself, and the steps are kept as an example. What you "
            "send or buy while recording is real."
        )

    def _record(self) -> None:
        goal, url = self.goal.text().strip(), self.url.text().strip()
        if url and "://" not in url:
            url = f"https://{url}"
        self.record.setEnabled(False)

        def started(_: Any) -> None:
            self.record.setEnabled(True)
            self.goal.clear()
            self.goal.setPlaceholderText("The answer or result, for example: the mug is ordered")
            self.result.setText(f"Recording: {goal}")
            self._set_recording(True)

        def failed(problem: str) -> None:
            self.record.setEnabled(True)
            self.result.setText(problem)

        self._engine.run(
            self._engine.record(goal, self._engine.profile, url), started, failed
        )

    def _keep(self) -> None:
        if not self.goal.text().strip():
            self.result.setText("Write the answer or result first, for example: done.")
            self.goal.setFocus()
            return
        self._finish(self.goal.text())

    def _finish(self, answer: str | None) -> None:
        def finished(text: str) -> None:
            self.goal.clear()
            self.goal.setPlaceholderText("The task you will do, for example: order a green mug")
            self._set_recording(False)
            self.result.setText(text)
            self.shown()

        self._engine.run(
            self._engine.finish_recording(answer),
            lambda steps: finished(f"Kept with {steps} steps." if steps else "Nothing was kept."),
            finished,
        )

    # Models

    def _comparing(self, comparing: bool) -> None:
        self.compare.setEnabled(not comparing)
        self.back.setEnabled(not comparing and self._engine.releases.previous is not None)
        self.stop.setVisible(comparing)

    def _compare(self) -> None:
        def finished(text: str) -> None:
            self._comparing(False)
            self._show_model()
            self.result.setText(text)

        self._comparing(True)
        self.result.setText("Testing. The first result can take a minute.")
        self._engine.run(
            self._engine.compare(self.candidate.text()),
            lambda d: finished(
                f"{d.reason} {d.candidate}: {d.after} of {d.total}. "
                f"{d.current}: {d.before} of {d.total}."
            ),
            finished,
        )

    def on_event(self, kind: str, data: dict[str, Any]) -> None:
        if kind == "compared":
            self.result.setText(f"Testing {data['model']}: {data['done']} of {data['total']} tasks.")

    def _back(self) -> None:
        def finished(_: Any) -> None:
            self._show_model()
            self.result.setText(f"{self._engine.preferences.model} is used again.")

        self._engine.run(self._engine.roll_back(), finished, self.result.setText)
