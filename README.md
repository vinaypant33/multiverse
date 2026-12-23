# multiverse

A Python library, and later a desktop app, that lets small local language models control a real Chrome or Edge browser. Work in progress: see [PROGRESS.md](PROGRESS.md) and the [architecture](docs/ARCHITECTURE.md).

## Setup (Windows, Python 3.11+)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
```

## Demo

Opens two separate profiles on https://example.com:

```powershell
.venv\Scripts\python examples\two_profiles.py
```

The tools demo fills in a local form and asks before submitting it:

```powershell
.venv\Scripts\python examples\tools_demo.py
```

For the first demo, add `--browser edge` to use Edge when the demo profiles are first created.

## Tests

```powershell
.venv\Scripts\python -m pytest
```

## Use from Python

```python
import asyncio
from multiverse import ProfileManager

async def main():
    async with ProfileManager() as manager:
        manager.create("work")
        profile = await manager.open("work")
        tab = await profile.session.first_tab()
        print(await tab.navigate("https://example.com"))

asyncio.run(main())
```

## Tools

`open_url`, `read_page`, `find_element`, `click`, `click_by_description`, `type_text`, `press_key`, `scroll`, `select_option`, `wait_for`, `screenshot`, `list_tabs`, `switch_tab`, `go_back`

```python
from multiverse.tools import Toolbox

async def ask(request):              # called before sending, submitting, buying or deleting
    print(request.action, request.target, request.details)
    return False                     # only True allows it

async with Toolbox(profile.session, approver=ask) as tools:
    page = await tools.run("read_page")
    await tools.run("click", {"element_id": 12})
```

Each call returns `success`, `method_used`, `result`, `error` and `duration`. `Toolbox.schemas()` gives the definitions for language model tool calls.

## Vision fallback

If a normal click fails, or something has no ID, Multiverse can look at the screen with a local vision model and use the real mouse. Start the LM Studio server, then:

```powershell
.venv\Scripts\python examples\vision_demo.py
```

```python
from multiverse.vision import VisionSettings

async with Toolbox(profile.session, approver=ask, vision=VisionSettings()) as tools:
    await tools.run("click_by_description", {"description": "red circle"})
```

Moving the mouse or pressing Ctrl+Alt+Q stops everything. Settings: `MULTIVERSE_VISION_URL`, `MULTIVERSE_VISION_MODEL`, `MULTIVERSE_STOP_HOTKEY`.

Set `MULTIVERSE_TEST_BROWSER=edge` to run the tool tests in Edge.

Profiles contain login data. They are stored in `%USERPROFILE%\.multiverse`, outside this folder.
