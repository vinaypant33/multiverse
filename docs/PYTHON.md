# Python library

New to Webhand? Start with the [tutorial](TUTORIAL.md).

## Profiles

A profile is a separate browser with its own logins. It is stored in `%USERPROFILE%\.webhand`.

```python
import asyncio

from webhand import ProfileManager


async def main():
    async with ProfileManager() as manager:
        profile = await manager.open("work", create=True)
        tab = await profile.session.first_tab()
        page = await tab.navigate("https://example.com")
        print(page.title)


asyncio.run(main())
```

`manager.create("work", "edge")` makes a profile that uses Edge. `manager.list()` shows all profiles, and `await manager.delete("work", confirm=True)` removes one permanently, with its logins.

## Tools

Use the tools directly when you know the steps. No model is needed.

| Tool | What it does |
|---|---|
| `open_url`, `go_back` | Open a page, go back |
| `read_page` | Text of the page, and its buttons, links and fields with an ID |
| `find_element` | Find a button, link or field by name |
| `click`, `type_text`, `select_option`, `press_key` | Use the page |
| `scroll`, `wait_for` | Scroll, wait for a text or address |
| `list_tabs`, `switch_tab` | Work with tabs |
| `screenshot` | Save a picture with private fields masked |
| `click_by_description` | Find something on the screen with a vision model and click it with the real mouse |

```python
import asyncio

from webhand import ProfileManager
from webhand.tools import Toolbox


async def ask(request):
    print(request.action, request.target, request.details)
    return input("Type yes to allow: ") == "yes"


async def main():
    async with ProfileManager() as manager:
        profile = await manager.open("work", create=True)
        async with Toolbox(profile.session, approver=ask) as tools:
            await tools.run("open_url", {"url": "https://example.com"})
            found = await tools.run("find_element", {"text": "Learn more"})
            if found.success:
                link = found.result["elements"][0]
                clicked = await tools.run("click", {"element_id": link["id"]})
                print(link["name"], clicked.success)
            else:
                print(found.error.message)


asyncio.run(main())
```

`ask` is called before anything is sent, submitted, bought or deleted. The action runs only if it returns `True`. Without an `approver`, such actions are refused.

Each call returns `success`, `method_used`, `result`, `error` and `duration`. A failed tool does not raise an exception; read `error.code` and `error.message`. `Toolbox.schemas()` gives the definitions for the tool calls of a language model.

## Agent

The agent works out the steps itself. Turn on the LM Studio server first.

```python
import asyncio

from webhand import ProfileManager
from webhand.agent import Agent, AgentSettings
from webhand.tools import Toolbox


async def approve(request):
    print(request.action, request.target, request.details)
    return input("Type yes to allow: ") == "yes"


async def ask(question):
    return input(f"{question} ")


async def main():
    async with ProfileManager() as manager:
        profile = await manager.open("work", create=True)
        async with Toolbox(profile.session, approver=approve) as tools:
            await tools.run("open_url", {"url": "https://example.com"})
            async with Agent(tools, AgentSettings(max_steps=25), ask=ask) as agent:
                result = await agent.run("What is this page about?")
                print(result.status, result.answer)


asyncio.run(main())
```

`ask` is used when the agent needs something from you, for example a login.

## Real mouse

If a normal click fails, or something has no ID, Webhand can look at the screen and use the real mouse:

```python
from webhand.vision import VisionSettings

async with Toolbox(profile.session, approver=ask, vision=VisionSettings()) as tools:
    await tools.run("click_by_description", {"description": "red circle"})
```

Moving the mouse or pressing Ctrl+Alt+Q stops everything. After a stop, call `tools.stop.resume()` before the next action. On the command line, add `--vision`.

## Settings

| Variable | Purpose |
|---|---|
| `WEBHAND_MODEL` | Another local model; it must support tool calls |
| `WEBHAND_MODEL_URL` | Another local model server |
| `WEBHAND_VISION_MODEL`, `WEBHAND_VISION_URL` | The same for the real mouse |
| `WEBHAND_STOP_HOTKEY` | Instead of Ctrl+Alt+Q |
| `WEBHAND_HOME` | Another folder for profiles, history and models |

They are read by the `webhand` command and by `AgentSettings.from_environment()` and `VisionSettings.from_environment()`. The app has its own settings page.
