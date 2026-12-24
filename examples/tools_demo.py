import asyncio

from multiverse import ProfileManager
from multiverse.testsite import LocalSite
from multiverse.tools import Toolbox


async def ask(request):
    print(f"\nMay I {request.action} {request.target}?")
    print(*request.details, sep="\n")
    answer = await asyncio.to_thread(input, "Type yes to allow: ")
    return answer.strip().lower() == "yes"


async def main():
    with LocalSite() as site:
        async with ProfileManager() as manager:
            profile = await manager.open("demo-one", create=True)
            async with Toolbox(profile.session, approver=ask) as tools:
                async def use(tool, **values):
                    outcome = await tools.run(tool, values)
                    if not outcome.success:
                        raise SystemExit(outcome.error.message)
                    print(tool, "- done")
                    return outcome.result

                async def find(name):
                    return (await use("find_element", text=name))["elements"][0]["id"]

                await use("open_url", url=f"{site.url}/form")
                await use("type_text", element_id=await find("Full name"), text="Asha Rao")
                await use("type_text", element_id=await find("Message"), text="नमस्ते, hello!")
                await use("select_option", element_id=await find("Country"), option="India")
                await use("click", element_id=await find("Submit form"))

                print(f"\nForms received: {len(site.submissions)}")
                await asyncio.to_thread(input, "Press Enter to close the browser. ")


asyncio.run(main())
