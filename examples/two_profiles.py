import asyncio

from multiverse import ProfileManager


async def main():
    async with ProfileManager() as manager:
        for name in ("demo-one", "demo-two"):
            profile = await manager.open(name, create=True)
            tab = await profile.session.first_tab()
            page = await tab.navigate("https://example.com")
            print(f"{name}: {page.title}")
        await asyncio.to_thread(input, "Press Enter to close both browsers. ")


asyncio.run(main())
