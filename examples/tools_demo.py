"""Use the tools on a local form. Nothing leaves this computer.

The demo fills in a form and then asks you before submitting it.
"""

from __future__ import annotations

import argparse
import asyncio

from multiverse import ProfileManager
from multiverse.safety import ApprovalRequest
from multiverse.testsite import LocalSite
from multiverse.tools import Toolbox


async def ask_in_terminal(request: ApprovalRequest) -> bool:
    print(f"\nMay I {request.action} {request.target}? {request.reason}")
    for detail in request.details:
        print(f"    {detail}")
    answer = await asyncio.to_thread(input, "Type yes to allow: ")
    return answer.strip().lower() == "yes"


async def always_yes(request: ApprovalRequest) -> bool:
    print(f"\nApproved automatically: {request.action} {request.target}")
    return True


async def run(headless: bool, automatic: bool) -> None:
    with LocalSite() as site:
        async with ProfileManager() as manager:
            if "demo-one" not in {profile.name for profile in manager.list()}:
                manager.create("demo-one")
            profile = await manager.open("demo-one", headless=headless)
            approver = always_yes if automatic else ask_in_terminal
            async with Toolbox(profile.session, approver=approver) as tools:

                async def use(name: str, **arguments) -> dict:
                    outcome = await tools.run(name, arguments)
                    status = "ok" if outcome.success else f"failed ({outcome.error.message})"
                    print(f"{name:14} {outcome.duration:5.2f} s  {status}")
                    return outcome.result or {}

                async def find(text: str) -> int:
                    return (await use("find_element", text=text))["elements"][0]["id"]

                await use("open_url", url=f"{site.url}/form")
                page = await use("read_page")
                for element in page["elements"]:
                    print(f"    [{element['id']}] {element['role']} \"{element['name']}\"")
                await use("type_text", element_id=await find("Full name"), text="Asha Rao")
                await use("type_text", element_id=await find("Message"), text="नमस्ते, hello!")
                await use("select_option", element_id=await find("Country"), option="India")
                shot = await use("screenshot")
                print(f"    saved to {shot['path']}")
                await use("click", element_id=await find("Submit form"))
                print(f"\nForms received by the local server: {len(site.submissions)}")
                if not automatic:
                    await asyncio.to_thread(input, "Press Enter to close the browser. ")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", action="store_true", help="do not show the window")
    parser.add_argument("--yes", action="store_true", help="approve and finish automatically")
    options = parser.parse_args()
    asyncio.run(run(options.headless, options.yes))


if __name__ == "__main__":
    main()
