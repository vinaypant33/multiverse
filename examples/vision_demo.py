"""Complete a task on a page that is only a drawing, using the real mouse.

The page has no buttons that code could find, so Multiverse looks at the
screen with the local vision model. Do not touch the mouse while it works:
moving it stops everything, and so does the hotkey Ctrl+Alt+Q.
"""

from __future__ import annotations

import asyncio

from multiverse import ProfileManager
from multiverse.testsite import LocalSite
from multiverse.tools import Toolbox
from multiverse.vision import VisionSettings

STEPS = (
    ("Start button", "Choose the red circle"),
    ("red circle", "Almost done"),
    ("Finish button", "Task complete"),
)


async def main() -> None:
    settings = VisionSettings.from_environment()
    print(f"This moves your real mouse. To stop, move the mouse or press {settings.stop_hotkey}.")
    await asyncio.to_thread(input, "Press Enter to start. ")
    with LocalSite() as site:
        async with ProfileManager() as manager:
            if "demo-one" not in {profile.name for profile in manager.list()}:
                manager.create("demo-one")
            profile = await manager.open("demo-one")
            async with Toolbox(profile.session, vision=settings) as tools:
                await tools.run("open_url", {"url": f"{site.url}/canvas"})
                print("The first step also loads the model, which can take a minute.")
                for target, expected in STEPS:
                    outcome = await tools.run(
                        "click_by_description",
                        {"description": target, "expected_result": expected},
                    )
                    if not outcome.success:
                        print(f"{target}: {outcome.error.message}")
                        break
                    print(f"{target}: clicked in {outcome.duration:.1f} s ({outcome.method_used})")
                else:
                    print("Task complete.")
                await asyncio.to_thread(input, "Press Enter to close the browser. ")


if __name__ == "__main__":
    asyncio.run(main())
