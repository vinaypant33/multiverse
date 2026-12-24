# Webhand

A Python library and desktop app that lets small local language models control a real Chrome or Edge browser, by text, voice or code. Everything runs on your computer. What works and what does not yet: see [PROGRESS.md](https://github.com/vinaypant33/webhand/blob/main/PROGRESS.md) and the [architecture](https://github.com/vinaypant33/webhand/blob/main/docs/ARCHITECTURE.md).

## Setup (Windows, Python 3.11+)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install "webhand[app,voice]"
```

Leave out `[app,voice]` if you only want the Python library. To work on the code, or to run the demos and tests below, download the repository and install from its folder instead:

```powershell
.venv\Scripts\python -m pip install -e ".[dev,voice,app]"
```

You also need [LM Studio](https://lmstudio.ai) with `qwen/qwen3-vl-8b` (about 8 GB of graphics memory) and its local server turned on. For voice, download the speech models once (about 2.5 GB). After that nothing needs the internet:

```powershell
.venv\Scripts\python -m webhand.voice.models small turbo
```

## Desktop app

```powershell
.venv\Scripts\python -m webhand.app
```

| Screen | What it does |
|---|---|
| Agent | Start, pause and stop a task; answer approval questions |
| Voice | Turn voice on, correct what was understood |
| History | Every task from the app, voice and other programs |
| Profiles | Separate browsers with their own logins |
| Learning | Examples, demonstrations, and testing a new model |
| Settings | Model, limits, hotkeys, voice, access for other programs |

## Voice

Press Ctrl+Alt+Space in any program and speak English, Hindi or Hinglish. The text is shown for 3 seconds so that you can correct it. During a spoken task these words work without the language model:

| | English | Hindi |
|---|---|---|
| Stop | stop | रुको, रुक जाओ, बस करो |
| Pause, continue | pause, continue | एक मिनट, आगे बढ़ो |
| Back, repeat | go back, repeat that | वापस जाओ, फिर से बोलो |

Before anything is sent, bought or deleted, the details are read out and only a clear yes counts. Never say passwords. The status bar shows when the microphone is on.

Computer-made voices are a poor test for short Hindi words. Measure with your own voice:

```powershell
.venv\Scripts\python -m tests.voice_benchmark --record
```

```powershell
.venv\Scripts\python -m tests.voice_benchmark --mine
```

## Other programs, such as Worktown

Turn on "Allow other programs" in the settings. The address is `http://127.0.0.1:18230`. Every request needs `Authorization: Bearer <token>`; the token is in `%USERPROFILE%\.webhand\api_token.txt`. A program with the token can start tasks and answer approval questions, so only give it to programs you trust.

| Request | Purpose |
|---|---|
| `POST /tasks` with `goal`, and optionally `url`, `profile`, `source` | Start a task; returns `task_id` |
| `GET /tasks/{id}` | Status, steps, result and open questions |
| `POST /tasks/{id}/stop` | Stop it |
| `GET /approvals` | Everything that waits for an answer |
| `POST /approvals/{id}` with `{"allow": true}` or `{"answer": "text"}` | Answer |

A complete example without extra packages: [examples/worktown_call.py](https://github.com/vinaypant33/webhand/blob/main/examples/worktown_call.py)

```powershell
.venv\Scripts\python examples\worktown_call.py
```

## Learning

Learning is off until you turn it on. Then each task ends with "Was this correct?", and nothing is stored before you answer. You can also record how you do a task yourself. Examples can be viewed, deleted and exported as training data.

A new model is used only if it passes more of 50 fixed tasks than the current one and does nothing without asking. One click goes back. Training itself is not included yet; see [PROGRESS.md](https://github.com/vinaypant33/webhand/blob/main/PROGRESS.md).

## Demos

Opens two separate profiles on https://example.com:

```powershell
.venv\Scripts\python examples\two_profiles.py
```

The tools demo fills in a local form and asks before submitting it:

```powershell
.venv\Scripts\python examples\tools_demo.py
```

## Tests

```powershell
.venv\Scripts\python -m pytest
```

## Use from Python

```python
import asyncio
from webhand import ProfileManager

async def main():
    async with ProfileManager() as manager:
        profile = await manager.open("work", create=True)
        tab = await profile.session.first_tab()
        print(await tab.navigate("https://example.com"))

asyncio.run(main())
```

## Tools

`open_url`, `read_page`, `find_element`, `click`, `click_by_description`, `type_text`, `press_key`, `scroll`, `select_option`, `wait_for`, `screenshot`, `list_tabs`, `switch_tab`, `go_back`

```python
from webhand.tools import Toolbox

async def ask(request):
    print(request.action, request.target, request.details)
    return False

async with Toolbox(profile.session, approver=ask) as tools:
    page = await tools.run("read_page")
    await tools.run("click", {"element_id": 12})
```

`ask` is called before anything is sent, submitted, bought or deleted. The action runs only if it returns `True`.

Each call returns `success`, `method_used`, `result`, `error` and `duration`. `Toolbox.schemas()` gives the definitions for language model tool calls.

## Agent

Start the LM Studio server, then give a goal in English, Hindi or Hinglish:

```powershell
.venv\Scripts\python -m webhand --url https://example.com "What is this page about?"
```

Without a goal it asks for one, and keeps asking for the next. `--vision` also allows the real mouse. It asks you before it sends, submits, buys or deletes anything; only `yes` allows it. Logins and CAPTCHAs are left to you.

```python
from webhand import ProfileManager
from webhand.agent import Agent, AgentSettings
from webhand.tools import Toolbox

async with ProfileManager() as manager:
    profile = await manager.open("work")
    async with Toolbox(profile.session, approver=approve) as tools:
        async with Agent(tools, AgentSettings(max_steps=25, max_seconds=300), ask=ask) as agent:
            result = await agent.run("Find the opening hours")
            print(result.status, result.answer)
```

Choose another local model with `WEBHAND_MODEL`, or another local server with `WEBHAND_MODEL_URL`. The model must support tool calling.

Measure the agent on local practice pages, in a hidden browser:

```powershell
.venv\Scripts\python -m tests.benchmark
```

## Vision fallback

If a normal click fails, or something has no ID, Webhand can look at the screen with a local vision model and use the real mouse. Start the LM Studio server, then:

```powershell
.venv\Scripts\python examples\vision_demo.py
```

```python
from webhand.vision import VisionSettings

async with Toolbox(profile.session, approver=ask, vision=VisionSettings()) as tools:
    await tools.run("click_by_description", {"description": "red circle"})
```

Moving the mouse or pressing Ctrl+Alt+Q stops everything. Settings: `WEBHAND_VISION_URL`, `WEBHAND_VISION_MODEL`, `WEBHAND_STOP_HOTKEY`.

Set `WEBHAND_TEST_BROWSER=edge` to run the tool tests in Edge.

Profiles contain login data. They are stored in `%USERPROFILE%\.webhand`, outside this folder.

## Licence

[MIT](https://github.com/vinaypant33/webhand/blob/main/LICENSE). The voice and app packages are separate and have their own licences; one voice dependency, `phonemizer`, uses GPL-3.0.
