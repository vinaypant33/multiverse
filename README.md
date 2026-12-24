<h1 align="center">Webhand</h1>

<p align="center">
  Tell your browser what to do, by text, by voice or from Python.<br>
  The AI model runs on your own PC.
</p>

<p align="center">
  <img alt="Windows" src="https://img.shields.io/badge/platform-Windows-0b6e75">
  <img alt="Python 3.11 or newer" src="https://img.shields.io/badge/python-3.11%2B-0b6e75">
  <img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-0b6e75">
  <img alt="Status: alpha" src="https://img.shields.io/badge/status-alpha-e2b93b">
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/vinaypant33/webhand/main/docs/images/agent-dark.png">
    <img alt="Webhand asks before it places an order" src="https://raw.githubusercontent.com/vinaypant33/webhand/main/docs/images/agent-light.png" width="760">
  </picture>
</p>

Webhand controls the Chrome or Edge you already have. Write "add the Red Mug and the Steel Bottle to the cart", and a small local model works through the page step by step. Before it sends, buys or deletes anything, it stops and asks you.

## What you get

- **Private:** the model, your logins and your history stay on your PC.
- **Asks first:** the approval rules are ordinary code, so neither the model nor a web page can skip them.
- **Three ways to use it:** a desktop app, a command, and a Python library.
- **Hindi, English and Hinglish**, typed or spoken.
- **Separate profiles**, each with its own logins.
- **A second way to click:** if the normal way fails, it can look at the screen and use the real mouse.

## Install

You need Windows, Python 3.11 or newer, and Chrome or Edge.

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install "webhand[app,voice] @ git+https://github.com/vinaypant33/webhand.git"
```

This installs from GitHub and needs [Git](https://git-scm.com). Leave out `[app,voice]` if you only want the Python library.

To give tasks in words you also need a local model. This one uses about 8 GB of graphics memory:

1. Install [LM Studio](https://lmstudio.ai).
2. Download the model `qwen/qwen3-vl-8b` in it.
3. Turn on its local server.

## Start

The desktop app:

```powershell
.venv\Scripts\webhand-app
```

One task from the command line:

```powershell
.venv\Scripts\webhand --url https://example.com "What is this page about?"
```

From Python, without any model:

```python
import asyncio

from webhand import ProfileManager
from webhand.tools import Toolbox


async def main():
    async with ProfileManager() as manager:
        profile = await manager.open("work", create=True)
        async with Toolbox(profile.session) as tools:
            await tools.run("open_url", {"url": "https://example.com"})
            page = await tools.run("read_page")
            print(page.result["page_text"])


asyncio.run(main())
```

New to it? The [tutorial](https://github.com/vinaypant33/webhand/blob/main/docs/TUTORIAL.md) goes through everything step by step, on practice pages.

## Guides

| Guide | What is in it |
|---|---|
| [**Tutorial**](https://github.com/vinaypant33/webhand/blob/main/docs/TUTORIAL.md) | Start here: your first programs, step by step |
| [Desktop app and voice](https://github.com/vinaypant33/webhand/blob/main/docs/APP.md) | Screens, spoken commands, learning |
| [Python library](https://github.com/vinaypant33/webhand/blob/main/docs/PYTHON.md) | The 14 tools, the agent, approvals, settings |
| [Other programs](https://github.com/vinaypant33/webhand/blob/main/docs/API.md) | Start tasks over a local web address |
| [How it works](https://github.com/vinaypant33/webhand/blob/main/docs/ARCHITECTURE.md) | Design, safety, folders, hardware |
| [Progress](https://github.com/vinaypant33/webhand/blob/main/PROGRESS.md) | Test results and known limits |
| [Examples](https://github.com/vinaypant33/webhand/tree/main/examples) | Four short programs |

## Good to know

Webhand is an early version.

- With the 8B model it completed 45 of 50 test tasks on practice pages. Real websites are harder, so watch it when it matters.
- Voice has only been tested with computer-made voices. A spoken "yes" is not recognised reliably yet; use the button on the screen to approve.
- Passwords, one-time codes, card numbers and CAPTCHAs are always left to you.
- Follow the rules of the websites you use it on.

## Work on the code

```powershell
git clone https://github.com/vinaypant33/webhand.git
cd webhand
py -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev,app,voice]"
.venv\Scripts\python -m pytest
```

Found a problem? [Open an issue](https://github.com/vinaypant33/webhand/issues).

## Licence

[MIT](https://github.com/vinaypant33/webhand/blob/main/LICENSE). The app and voice packages have their own licences; one voice dependency, `phonemizer`, uses GPL-3.0.
