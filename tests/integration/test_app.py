"""The desktop app without a visible window: real browser, scripted model."""

import json
import os
import time
import urllib.request

import httpx
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from multiverse.api import read_token
from multiverse.app.engine import Engine
from multiverse.app.style import apply_style
from multiverse.app.window import MainWindow
from multiverse.preferences import Preferences

from .test_agent_rules import DONE, Script

pytestmark = pytest.mark.browser
DELETE = ("click", {"element": "Delete all messages"})


class App:
    def __init__(self, qt, engine, window, script, site):
        self.qt, self.engine, self.window = qt, engine, window
        self.script, self.site = script, site

    def until(self, ready, seconds=20):
        end = time.monotonic() + seconds
        while not ready():
            assert time.monotonic() < end, "It took too long."
            self.qt.processEvents()
            time.sleep(0.005)

    def start(self, goal, page, *calls):
        self.script.calls = list(calls)
        agent = self.window.agent
        agent.goal.setPlainText(goal)
        agent.url.setText(f"{self.site.url}/{page}")
        agent.start.click()
        self.until(lambda: agent.stop.isEnabled() or agent.start.isEnabled())

    def finish(self):
        self.until(lambda: self.window.agent.start.isEnabled())


@pytest.fixture(scope="module")
def qt():
    app = QApplication.instance() or QApplication([])
    apply_style(app)
    return app


@pytest.fixture
def app(qt, site, tmp_path, monkeypatch):
    monkeypatch.setenv("MULTIVERSE_HOME", str(tmp_path))
    script = Script()
    engine = Engine(Preferences(), headless=True, transport=httpx.MockTransport(script))
    window = MainWindow(engine)
    problems = []
    engine.problem.connect(problems.append)
    engine.start()
    window.show()
    app = App(qt, engine, window, script, site)
    app.problems = problems
    window.agent.shown()
    app.until(lambda: window.agent.profile.count() == 1)
    yield app
    window.close()
    assert not engine._thread.is_alive()


def test_a_task_from_the_app_appears_in_the_history(app):
    app.start("Look around", "shop", DONE)
    app.finish()
    agent = app.window.agent
    assert agent.state.text() == "Done. ok" and agent.log.count() == 2
    app.window.show_page(app.window.history)
    history = app.window.history
    assert [history.list.item(0, column).text() for column in (1, 2, 3)] == [
        "App", "Look around", "Done"
    ]
    assert history.steps.count() == 1
    history.delete.click()
    assert history.list.rowCount() == 0 and app.engine.history.list() == []


@pytest.mark.parametrize("allow", [True, False])
def test_the_question_box(app, allow):
    app.window.show_page(app.window.settings)
    app.start("Delete all", "inbox", DELETE, DONE)
    box = app.window.agent.question
    app.until(lambda: box.waiting)
    assert app.window._pages.currentWidget() is app.window.agent
    assert "Delete all messages" in box.text.text() and not box.isHidden()
    (box.allow if allow else box.refuse).click()
    app.finish()
    assert box.isHidden()
    assert app.window.agent.state.text().startswith("Done" if allow else "You said no")


def test_stop_while_a_question_is_open(app):
    app.start("Delete all", "inbox", DELETE, DONE)
    app.until(lambda: app.window.agent.question.waiting)
    app.window.agent.stop.click()
    app.finish()
    assert app.window.agent.state.text().startswith("Stopped")
    assert app.window.agent.question.isHidden()


def test_an_empty_goal_starts_nothing(app):
    app.window.agent.start.click()
    assert "Write what" in app.window.agent.state.text() and app.engine.service.current is None


def test_profiles(app, monkeypatch):
    page = app.window.profiles
    app.window.show_page(page)
    page.name.setText("work")
    page.create.click()
    app.until(lambda: page.list.rowCount() == 2)
    page.name.setText("Work")  # the same name again
    page.create.click()
    app.until(lambda: page.problem.text())
    names = [page.list.item(line, 0).text() for line in range(2)]
    page.list.selectRow(names.index("work"))
    page.open.click()
    app.until(lambda: page.close_it.isEnabled())
    page.close_it.click()
    app.until(lambda: page.open.isEnabled())
    monkeypatch.setattr("multiverse.app.pages.confirm", lambda *_: False)
    page.delete.click()
    assert page.list.rowCount() == 2
    monkeypatch.setattr("multiverse.app.pages.confirm", lambda *_: True)
    page.delete.click()
    app.until(lambda: page.list.rowCount() == 1)
    page.list.selectRow(0)
    assert not page.delete.isEnabled()  # the default profile stays


def test_settings_and_a_task_from_another_program(app):
    page = app.window.settings
    app.window.show_page(page)
    page.fields["model_url"].setText("https://example.com/v1")
    page.save.click()
    assert page.result.text() and app.engine.preferences == Preferences()
    page.fields["model_url"].setText(Preferences().model_url)
    page.fields["api_enabled"].setChecked(True)
    page.fields["api_port"].setValue(18765)
    page.save.click()
    app.until(lambda: page.result.text().startswith("Saved"))
    assert Preferences.load().api_port == 18765

    app.script.calls = [DONE]
    body = {"goal": "From Worktown", "url": f"{app.site.url}/shop"}
    request = urllib.request.Request(
        "http://127.0.0.1:18765/tasks", json.dumps(body).encode(),
        {"Authorization": f"Bearer {read_token()}"},
    )
    assert urllib.request.urlopen(request, timeout=5).status == 202
    app.until(lambda: app.engine.history.list() and app.engine.service.current is None)
    app.finish()
    app.window.show_page(app.window.history)
    assert app.window.history.list.item(0, 1).text() == "Worktown"


def test_learning(app, monkeypatch):
    page, agent = app.window.learning, app.window.agent
    app.window.show_page(page)
    assert not page.record.isEnabled()
    page.switch.click()
    app.until(lambda: page.record.isEnabled())
    app.start("Look around", "shop", DONE)
    app.finish()
    assert not agent.judge.isHidden() and app.engine.learning.list() == []
    agent._judge(True)
    app.until(lambda: app.engine.learning.list())
    assert agent.judge.isHidden()

    page.goal.setText("Do nothing")
    page.url.setText(f"{app.site.url}/shop")
    page.record.click()
    app.until(lambda: page.record.isHidden())
    page.goal.setText("It is done.")
    page.keep.click()
    app.until(lambda: page.list.rowCount() == 2)
    page.export.click()
    app.until(lambda: "Saved 2" in page.result.text() or "steps to" in page.result.text())
    monkeypatch.setattr("multiverse.app.learning_page.confirm", lambda *_: True)
    page.clear.click()
    assert page.list.rowCount() == 0


@pytest.mark.parametrize("better", [True, False])
def test_a_better_model_is_used_and_can_be_undone(app, better):
    from multiverse.learning.release import Decision

    page, old = app.window.learning, app.engine.preferences.model

    async def compare(candidate, book):
        return Decision(old, candidate, 30, 31, 50, better, "Reason.")

    app.engine.service.compare_models = compare
    app.window.show_page(page)
    page.candidate.setText("new")
    page.compare.click()
    app.until(lambda: page.result.text().startswith("Reason"))
    assert app.engine.preferences.model == ("new" if better else old)
    assert page.back.isEnabled() is better
    if better:
        assert Preferences.load().model == "new"
        page.back.click()
        app.until(lambda: app.engine.preferences.model == old and not page.back.isEnabled())


def test_correcting_what_was_heard(app):
    page, results = app.window.voice, []
    app.engine.run(app.engine._show_text("open the shop"), results.append)
    app.until(lambda: not page.review.isHidden())
    assert app.window._pages.currentWidget() is page
    page.text.setText("open the inbox")
    page.text.textEdited.emit("open the inbox")
    assert not page._timer.isActive()  # nothing starts by itself any more
    page.go.click()
    app.until(lambda: results)
    app.engine.run(app.engine._show_text("wrong"), results.append)
    app.until(lambda: not page.review.isHidden())
    page.cancel.click()
    app.until(lambda: len(results) == 2)
    assert results == ["open the inbox", None] and page.review.isHidden()
