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

Add `--browser edge` to use Edge when the demo profiles are first created.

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

Profiles contain login data. They are stored in `%USERPROFILE%\.multiverse`, outside this folder.
