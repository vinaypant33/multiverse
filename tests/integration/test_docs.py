import asyncio
import re
from pathlib import Path

import httpx
import pytest

from webhand import ProfileManager
from webhand.agent import Agent
from webhand.voice import listen, speak
from webhand.voice.assistant import VoiceAssistant

from .test_agent_rules import DONE, Script

pytestmark = pytest.mark.browser
DOCS = Path(__file__).parents[2]
PROGRAM = re.compile(r"```python\n(.*?)```(?:(?:(?!```).)*?```text\n(.*?)```)?", re.S)
FILES = ("README.md", "docs/GUIDE.md", "docs/TUTORIAL.md")


class Quiet:
    is_speaking, spoken = False, ""

    def __init__(self, *_):
        pass

    def open(self):
        pass

    def stop(self):
        pass

    close = stop

    async def read(self):
        await asyncio.sleep(60)

    async def say(self, text):
        pass


def programs():
    for file in FILES:
        text = (DOCS / file).read_text("utf-8")
        for part in re.split(r"(?m)^## ", text):
            for code, output in PROGRAM.findall(part):
                if "asyncio.run(" in code:
                    yield pytest.param(code, output, id=f"{file}: {part.splitlines()[0]}")


@pytest.mark.parametrize("code, output", list(programs()))
def test_every_documented_program_runs(code, output, tmp_path, monkeypatch, capsys):
    open_visible, make = ProfileManager.open, Agent.__init__

    def scripted(self, *arguments, **options):
        script = Script()
        script.calls = [DONE]
        make(self, *arguments, **options, transport=httpx.MockTransport(script))

    monkeypatch.setenv("WEBHAND_HOME", str(tmp_path / "home"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        ProfileManager, "open",
        lambda self, name, **options: open_visible(self, name, headless=True, **options),
    )
    monkeypatch.setattr(Agent, "__init__", scripted)
    for module, name in (
        (listen, "Microphone"), (listen, "Recogniser"), (listen, "SpeechDetector"),
        (speak, "Speaker"),
    ):
        monkeypatch.setattr(module, name, Quiet)
    monkeypatch.setattr(VoiceAssistant, "talk", lambda self: self.handle("What is this page?"))
    monkeypatch.setattr("builtins.input", lambda _="": "yes")
    exec(compile(code, "example", "exec"), {"__name__": "__main__"})
    printed = capsys.readouterr().out
    assert printed.strip()
    if output:
        assert printed == output


def test_links_between_files():
    for file in (DOCS / name for name in FILES):
        text = file.read_text("utf-8")
        for link in re.findall(r"\]\(([^)]+)\)", text):
            here = re.match(r"https://github.com/vinaypant33/webhand/(?:blob|tree)/main/(.+)", link)
            path, _, heading = link.partition("#")
            if here:
                assert (DOCS / here[1]).exists(), (file.name, link)
            elif not link.startswith("http") and path:
                assert (file.parent / path).exists(), (file.name, link)
            elif not path:
                names = [
                    re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
                    for title in re.findall(r"(?m)^#+ (.+)$", text)
                ]
                assert heading in names, (file.name, link)
