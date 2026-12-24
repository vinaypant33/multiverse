# Webhand

[![PyPI](https://img.shields.io/pypi/v/webhand)](https://pypi.org/project/webhand/)

A Python library that controls the Chrome or Edge you already have. Read pages, click, type and fill in forms with small tools, or describe a task in words and let a local AI model do it.

- **No extra browser and no driver.** It uses your installed Chrome or Edge.
- **Runs on your own computer.** The AI model, your logins and your data are not sent to a cloud service.
- **Asks first.** Your program decides before anything is sent, bought or deleted.
- **English, Hindi and Hinglish** for tasks in words.

## Install

You need Windows, Python 3.11 or newer, and Chrome or Edge.

```powershell
pip install webhand
```

Webhand is on [PyPI](https://pypi.org/project/webhand/). If pip says `Could not find a version that satisfies the requirement`, it probably belongs to a Python older than 3.11. Check with `pip --version`, or use the Python launcher, which normally picks your newest Python:

```powershell
py -m pip install webhand
```

Then also start your programs with `py`, for example `py first.py`.

## First program

```python
import asyncio

from webhand import ProfileManager
from webhand.tools import Toolbox


async def main():
    async with ProfileManager() as manager:
        profile = await manager.open("work", create=True)
        async with Toolbox(profile.session) as tools:
            await tools.run("open_url", {"url": "https://example.com"})
            page = await tools.run("read_page", {"whole_page": True})

            print(page.result["title"])
            for element in page.result["elements"]:
                print(element["id"], element["role"], element["name"])


asyncio.run(main())
```

```text
Example Domain
1 link Learn more
```

To click that link, use its number: `await tools.run("click", {"element_id": 1})`.

## Describe a task in words

This needs a local model. Install [LM Studio](https://lmstudio.ai), download `qwen/qwen3-vl-8b` in it (about 8 GB of graphics memory), and turn on its local server.

```python
import asyncio

from webhand import ProfileManager
from webhand.agent import Agent, AgentSettings
from webhand.tools import Toolbox


async def approve(request):
    print(f"May I {request.action} {request.target}?", *request.details)
    return input("Type yes to allow: ") == "yes"


async def main():
    async with ProfileManager() as manager:
        profile = await manager.open("work", create=True)
        async with Toolbox(profile.session, approver=approve) as tools:
            await tools.run("open_url", {"url": "https://example.com"})
            async with Agent(tools, AgentSettings()) as agent:
                result = await agent.run("What is this page about?")
                print(result.answer)


asyncio.run(main())
```

Or try it without writing a program:

```powershell
py -m webhand --url https://example.com "What is this page about?"
```

## Learn more

- **[Tutorial](https://github.com/vinaypant33/webhand/blob/main/docs/TUTORIAL.md):** start here. Read a page, fill in a form, save a price list and use the agent, step by step.
- **[Guide](https://github.com/vinaypant33/webhand/blob/main/docs/GUIDE.md):** all tools, profiles, approvals, real mouse, voice and settings.
- **[Examples](https://github.com/vinaypant33/webhand/tree/main/examples):** short programs to copy.

## Limits

- This is an early version. With the 8B model, the agent completed 45 of 50 test tasks on practice pages. Real websites are harder, so check important results.
- Passwords, one-time codes, card numbers and CAPTCHAs are always left to you.
- Follow the rules of the websites you use it on.

Found a problem? [Open an issue](https://github.com/vinaypant33/webhand/issues).

## Licence

[MIT](https://github.com/vinaypant33/webhand/blob/main/LICENSE)
