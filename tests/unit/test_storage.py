"""History, saved settings and the privacy filter."""

import json
import sqlite3

import pytest

from multiverse.agent import AgentResult, Step
from multiverse.history import HistoryStore
from multiverse.preferences import Preferences
from multiverse.privacy import hide_personal, hide_secrets


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("my password is hunter2 ok", "hunter2"), ("OTP 4821", "4821"), ("password: abc", "abc"),
        ("पासवर्ड है राम", "राम"), ("card 4111 1111 1111 1111 now", "4111"),
        ("password = s3cret!", "s3cret"), ("mera pin 9911 hai", "9911"),
    ],
)
def test_secrets_are_hidden(text, secret):
    assert secret not in hide_secrets(text)


@pytest.mark.parametrize(
    "text",
    ["change my password today", "order KX-4471 for Rs 1200 in 2026", "pin the message", "खाता"],
)
def test_ordinary_text_stays(text):
    assert hide_personal(text) == text


def test_personal_details_are_hidden_in_learning_data():
    text = hide_personal("write to a.b@c.com or +91 98765 43210")
    assert text == "write to [email] or [phone]"


def test_history(tmp_path):
    file = tmp_path / "h.sqlite3"
    store = HistoryStore(file)
    number = store.start("app", "work", "log in with password hunter22")
    store.add_step(number, Step(1, "note", "click", {}, True, "ok", "cdp", 0.5))
    assert store.get(number).status == "running" and "hunter22" not in store.get(number).goal
    store.finish(number, AgentResult("done", "Fine.", [], 3.0))
    other = store.start("worktown", "work", "zebra")
    assert [task.id for task in store.list()] == [other, number]
    assert store.steps(number)[0]["outcome"] == "ok"
    store.close()

    store = HistoryStore(file)  # the program ended while a task was running
    assert store.get(other).status == "interrupted" and store.get(number).status == "done"
    store.delete(number)
    assert store.get(number) is None and store.steps(number) == []
    store.delete()
    store.close()
    database = sqlite3.connect(file)
    assert [database.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
            for t in ("tasks", "steps")] == [0, 0]
    database.close()
    assert b"zebra" not in file.read_bytes()


def test_settings_survive_and_broken_ones_are_ignored(tmp_path):
    file = tmp_path / "settings.json"
    assert Preferences.load(file) == Preferences()
    Preferences(max_steps=9, wake_word="multiverse").save(file)
    assert Preferences.load(file).max_steps == 9
    file.write_text(json.dumps({"max_steps": "many", "unknown": 1, "headset": True}), "utf-8")
    assert Preferences.load(file) == Preferences(headset=True)
    file.write_text("{ broken", "utf-8")
    assert Preferences.load(file) == Preferences()


@pytest.mark.parametrize(
    "wrong",
    [{"model_url": "https://example.com/v1"}, {"api_port": 80}, {"stop_hotkey": "Banana"},
     {"stop_hotkey": "Ctrl+Alt+Space"}, {"max_steps": 0}],
)
def test_wrong_settings_are_refused(wrong):
    with pytest.raises(ValueError):
        Preferences(**wrong)
