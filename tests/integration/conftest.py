import asyncio
import os

import pytest

from multiverse.profiles import ProfileManager
from multiverse.testsite import LocalSite
from multiverse.tools import Toolbox


class User:
    """Stands in for the user: records every question and gives a set answer."""

    def __init__(self):
        self.answer = False
        self.questions = []

    async def __call__(self, request):
        self.questions.append(request)
        return self.answer


class Driver:
    """Short helpers around the toolbox."""

    def __init__(self, tools, site, user):
        self.tools, self.site, self.user = tools, site, user

    async def ok(self, tool, **arguments):
        outcome = await self.tools.run(tool, arguments)
        assert outcome.success, f"{tool}: {outcome.error}"
        assert outcome.method_used == "cdp" and outcome.error is None and outcome.duration >= 0
        return outcome.result

    async def fails(self, tool, code, **arguments):
        outcome = await self.tools.run(tool, arguments)
        assert not outcome.success and outcome.result is None, outcome
        assert outcome.error.code == code, outcome.error
        return outcome

    async def visit(self, page):
        return await self.ok("open_url", url=f"{self.site.url}/{page}")

    async def find(self, name):
        return (await self.ok("find_element", text=name))["elements"][0]["id"]

    async def click(self, name):
        return await self.ok("click", element_id=await self.find(name))

    async def text(self):
        return (await self.ok("read_page", whole_page=True))["page_text"]


@pytest.fixture
def site():
    with LocalSite() as site:
        yield site


@pytest.fixture
async def web(site, tmp_path):
    async with ProfileManager(tmp_path) as manager:
        manager.create("test", os.environ.get("MULTIVERSE_TEST_BROWSER", "chrome"))
        profile = await manager.open("test", headless=True)
        user = User()
        async with Toolbox(
            profile.session, approver=user, screenshots=tmp_path / "shots"
        ) as tools:
            yield Driver(tools, site, user)
