"""Open two separate profiles on https://example.com at the same time."""

from __future__ import annotations

import argparse
import asyncio

from multiverse import BrowserKind, ProfileManager

URL = "https://example.com"
NAMES = ("demo-one", "demo-two")


async def run(browser: BrowserKind, headless: bool, seconds: float | None) -> None:
    async with ProfileManager() as manager:
        existing = {profile.name for profile in manager.list()}
        for name in NAMES:
            if name not in existing:
                manager.create(name, browser)
        profiles = await asyncio.gather(
            *(manager.open(name, headless=headless) for name in NAMES)
        )

        async def visit(profile):
            tab = await profile.session.first_tab()
            return await tab.navigate(URL)

        pages = await asyncio.gather(*(visit(profile) for profile in profiles))
        for profile, page in zip(profiles, pages, strict=True):
            session = profile.session
            print(
                f"{profile.name}: {session.browser.kind.value} {session.browser.version}, "
                f"process {session.process_id}, port {session.port}, "
                f"'{page.title}' at {page.url}"
            )
        if seconds is None:
            await asyncio.to_thread(input, "Both profiles are open. Press Enter to close them. ")
        else:
            await asyncio.sleep(seconds)
    print("Both profiles are closed.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=[k.value for k in BrowserKind], default="chrome")
    parser.add_argument("--headless", action="store_true", help="do not show windows")
    parser.add_argument("--seconds", type=float, help="close after this long, without asking")
    options = parser.parse_args()
    asyncio.run(run(BrowserKind(options.browser), options.headless, options.seconds))


if __name__ == "__main__":
    main()
