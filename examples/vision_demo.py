import asyncio

from multiverse import ProfileManager
from multiverse.testsite import LocalSite
from multiverse.tools import Toolbox
from multiverse.vision import VisionSettings

STEPS = {
    "Start button": "Choose the red circle",
    "red circle": "Almost done",
    "Finish button": "Task complete",
}


async def main():
    settings = VisionSettings.from_environment()
    print(f"This moves your real mouse. To stop, move it or press {settings.stop_hotkey}.")
    await asyncio.to_thread(input, "Press Enter to start. ")

    with LocalSite() as site:
        async with ProfileManager() as manager:
            profile = await manager.open("demo-one", create=True)
            async with Toolbox(profile.session, vision=settings) as tools:
                await tools.run("open_url", {"url": f"{site.url}/canvas"})
                for target, expected in STEPS.items():
                    outcome = await tools.run(
                        "click_by_description",
                        {"description": target, "expected_result": expected},
                    )
                    if not outcome.success:
                        print(f"{target}: {outcome.error.message}")
                        break
                    print(f"{target}: clicked")
                await asyncio.to_thread(input, "Press Enter to close the browser. ")


asyncio.run(main())
