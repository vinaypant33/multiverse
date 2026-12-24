import asyncio
from types import SimpleNamespace

import numpy as np
import pytest

from multiverse.agent import AgentResult
from multiverse.safety import ApprovalRequest, StopController
from multiverse.voice.assistant import VoiceAssistant
from multiverse.voice.listen import BLOCK, Heard, Listener, SentenceEnd, once
from multiverse.voice.settings import VoiceSettings
from multiverse.voice.speak import readable
from multiverse.voice.words import contains_secret, control_word, is_echo, yes_or_no


@pytest.mark.parametrize(
    ("text", "word"),
    [
        ("Stop!", "stop"), ("ruko", "stop"), ("Ruko, ruko, ruko!", "stop"), ("रुको।", "stop"),
        ("please stop", "stop"), ("रुक जाओ", "stop"), ("Pause.", "pause"), ("एक मिनट", "pause"),
        ("Continue", "continue"), ("आगे बढ़ो", "continue"), ("Go back.", "back"),
        ("वापस जाओ", "back"), ("फिर से बोलो", "repeat"),
        ("बस्करोव।", "stop"), ("फिर्सी बुलोर.", "repeat"), ("आगी बरहुड", None), ("हाँ", None),
        ("रुक चाओ.", "stop"), ("वापस चाू। Go back.", "back"), ("Stop. Then go home.", None),
        ("जूते खोजो", None), ("कर दो", None),
        ("देख लो", None), ("रुपये", None), ("बता दो", None), ("राकेश", None), ("नहीं", None),
        ("stop the newsletter", None), ("रुको मत", None), ("open the bus stop page", None),
        ("", None), ("search for shoes", None), ("go back to school offers", None),
    ],
)
def test_control_words_only_count_alone(text, word):
    assert control_word(text) == word


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("Yes.", True), ("हाँ", True), ("हां, भेज दो।", True), ("haan ji", True), ("जी हाँ", True),
        ("No", False), ("नहीं", False), ("mat karo", False), ("no no no", False),
        ("yes but not now", None), ("maybe", None), ("yes no", None), ("हाँ नहीं", None),
        ("yesterday", None), ("", None), ("I said yes to the other one", None),
    ],
)
def test_only_a_clear_answer_counts(text, answer):
    assert yes_or_no(text) is answer


def test_secrets_and_echoes():
    for text in ("my password is hunter2", "OTP 4821", "मेरा पासवर्ड है राम", "pin is 1234"):
        assert contains_secret(text)
    for text in ("open the password settings page", "change my password", "order 2 pins"):
        assert not contains_secret(text)
    assert is_echo("the cart is", "The cart is empty.") and not is_echo("ruko", "The cart is empty.")


def test_sentence_end():
    end = SentenceEnd(end_silence=3 * BLOCK / 16000, max_seconds=1)
    assert not any(end.feed(p) for p in (0.9, 0.1, 0.9, 0.9)) and not end.started  # a click
    assert not end.feed(0.9) and end.started
    assert [end.feed(p) for p in (0.9, 0.1, 0.1, 0.9, 0.1, 0.1, 0.1)] == [False] * 6 + [True]
    endless = SentenceEnd(1, max_seconds=10 * BLOCK / 16000)
    assert [endless.feed(0.9) for _ in range(13)].index(True) == 12


@pytest.mark.parametrize(
    ("text", "result"),
    [
        ("Stop. Stop.", "Stop."), ("Stop.", "Stop."), ("a b. a b. a b. a", "a b."),
        ("One. Two. One. Two.", "One. Two."), ("One. Two.", "One. Two."), ("", ""),
        ("हां भेज दो। हां भेज दो।", "हां भेज दो।"), ("Search Mr. Smith", "Search Mr. Smith"),
    ],
)
def test_repeated_text_is_shortened(text, result):
    assert once(text) == result


def test_readable():
    assert readable("See **this**: https://x.y/z now") == "See this : now"
    assert len(readable("word " * 500)) <= 401


class Room:
    """A pretend user, microphone, recogniser and loudspeaker."""

    def __init__(self):
        self.sounds, self.said, self.shown = asyncio.Queue(), [], []
        self.spoken, self.is_speaking, self.open, self.silenced = "", False, False, 0
        self.speech_time = 0.0

    async def sentence(self, wait_seconds=None, on_start=None):
        text = await self.sounds.get()
        if on_start:
            on_start()
        return text

    async def recognise(self, text):
        return Heard(text, "en", True, 0.0)

    async def say(self, text):
        self.said.append(text)
        self.spoken, self.is_speaking = text, True
        await asyncio.sleep(self.speech_time)
        self.is_speaking = False

    def stop(self):
        self.silenced += 1

    def hear(self, *texts):
        for text in texts:
            self.sounds.put_nowait(text)


@pytest.fixture
def room():
    return Room()


def connect(room, work, **settings):
    mic = SimpleNamespace(
        open=lambda: setattr(room, "open", True), close=lambda: setattr(room, "open", False)
    )
    assistant = VoiceAssistant(
        VoiceSettings(**settings), mic, room, room, room,
        on_text=lambda who, text: room.shown.append((who, text)),
    )
    stop = StopController()
    room.goals, room.paused = [], []

    async def run(goal):
        room.goals.append(goal)
        from multiverse.errors import StoppedError

        try:
            return await stop.run(work(assistant))
        except StoppedError as error:
            return AgentResult("stopped", str(error))

    async def go_back(name, arguments=None):
        return SimpleNamespace(success=True)

    agent = SimpleNamespace(
        run=run, is_paused=False,
        pause=lambda: room.paused.append(True), resume=lambda: room.paused.append(False),
    )
    assistant.connect(agent, SimpleNamespace(stop=stop, run=go_back))
    return assistant


async def answer(_):
    return AgentResult("done", "The kettle costs 1200.")


async def forever(_):
    await asyncio.sleep(30)


async def test_a_spoken_request(room):
    assistant = connect(room, answer)
    room.hear("How much is the kettle?")
    result = await assistant.talk()
    assert result.success and room.goals == ["How much is the kettle?"]
    assert room.said[-1] == "The kettle costs 1200." and not room.open


async def test_stop_halts_at_once_without_a_model(room):
    assistant = connect(room, forever)
    room.hear("do something long")
    talk = asyncio.create_task(assistant.talk())
    await asyncio.sleep(0.05)
    assert room.open and assistant.is_working
    room.hear("some chat nearby", "ruko")
    result = await asyncio.wait_for(talk, 1)
    assert result.status == "stopped" and room.goals == ["do something long"]


async def test_pause_and_continue(room):
    assistant = connect(room, forever)
    room.hear("do something long")
    talk = asyncio.create_task(assistant.talk())
    await asyncio.sleep(0.05)
    room.hear("pause", "जारी रखो", "stop")
    await asyncio.wait_for(talk, 1)
    # "pause": hold, pause. "continue": hold, go on, continue. "stop": hold.
    assert room.paused == [True, True, True, False, False, True]


async def test_the_agent_holds_still_while_someone_speaks(room):
    assistant = connect(room, forever)
    room.hear("do something long")
    talk = asyncio.create_task(assistant.talk())
    await asyncio.sleep(0.05)
    room.hear("nice weather today")
    await asyncio.sleep(0.05)
    assert room.paused == [True, False] and assistant.is_working
    room.hear("stop")
    await asyncio.wait_for(talk, 1)


@pytest.mark.parametrize(
    ("reply", "allowed"), [("yes", True), ("हाँ", True), ("no", False), ("hmm maybe", False)]
)
async def test_approval_needs_a_clear_yes(room, reply, allowed):
    answers = []

    async def work(assistant):
        speaker = asyncio.create_task(assistant.approve(
            ApprovalRequest("click", 'button "Send"', "x", "http://x", ("To: Ravi",))
        ))
        await asyncio.sleep(0.05)
        room.hear(reply)
        answers.append(await speaker)
        return AgentResult("done", "ok")

    room.hear("send it")
    await asyncio.wait_for(connect(room, work).talk(), 2)
    assert answers == [allowed] and any("Ravi" in text for text in room.said)


async def test_own_voice_and_early_words_are_no_answer(room):
    """A yes that overlaps with the question does not count."""
    answers = []

    async def work(assistant):
        room.speech_time = 0.1
        question = asyncio.create_task(assistant.approve(
            ApprovalRequest("click", 'button "Buy"', "x", "http://x")
        ))
        await asyncio.sleep(0.05)
        room.hear("Say yes or no", "yes")  # while the app is speaking
        await asyncio.sleep(0.3)
        assert not question.done()
        room.hear("no")
        answers.append(await question)
        return AgentResult("done", "ok")

    room.hear("buy it")
    await asyncio.wait_for(connect(room, work).talk(), 3)
    assert answers == [False]


async def test_spoken_passwords_are_refused_and_not_shown(room):
    assistant = connect(room, answer)
    room.hear("log in, my password is hunter2")
    assert await assistant.talk() is None
    assert room.goals == [] and "hunter2" not in str(room.shown + room.said)


async def test_wake_word(room):
    assistant = connect(room, answer, wake_word="multiverse")
    room.hear("nice weather today", "Multiverse, search for shoes")
    await asyncio.wait_for(assistant.wait_for_wake_word(), 1)
    assert room.goals == ["search for shoes"]


async def test_listener_returns_the_whole_sentence():
    class Tape:
        def __init__(self):
            self.blocks = iter([0.0] * 20 + [1.0] * 30 + [0.0] * 60)

        async def read(self):
            return np.full(BLOCK, next(self.blocks), dtype=np.float32)

    detector = SimpleNamespace(reset=lambda: None, probability=lambda block: float(block[0]))
    sound = await Listener(Tape(), detector, VoiceSettings(end_silence=0.5)).sentence(5)
    assert (sound == 1).sum() == 30 * BLOCK
    quiet = Tape()
    quiet.blocks = iter([0.0] * 400)
    assert await Listener(quiet, detector, VoiceSettings()).sentence(2) is None
