# Tutorial

In about 20 minutes you will write small programs that read a page, click, fill in a form, handle problems and save a price list. At the end, a local AI model does the work for you.

You only need basic Python. Everything happens on practice pages that come with Webhand, so nothing you do here reaches a real website.

1. [Install](#1-install)
2. [Open and read a page](#2-open-and-read-a-page)
3. [Find something and click it](#3-find-something-and-click-it)
4. [Fill in a form](#4-fill-in-a-form)
5. [Handle problems](#5-handle-problems)
6. [Save a price list](#6-save-a-price-list)
7. [Let the agent do it](#7-let-the-agent-do-it)
8. [Use it on a real website](#8-use-it-on-a-real-website)
9. [If something does not work](#9-if-something-does-not-work)

## 1. Install

You need Windows, Python 3.11 or newer, and Chrome or Edge. Open PowerShell in an empty folder:

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install "webhand @ git+https://github.com/vinaypant33/webhand.git"
```

This installs Webhand from GitHub and needs [Git](https://git-scm.com). Save each program below as a file, for example `first.py`, and run it like this:

```powershell
.venv\Scripts\python first.py
```

## 2. Open and read a page

```python
import asyncio

from webhand import ProfileManager
from webhand.testsite import LocalSite
from webhand.tools import Toolbox


async def main():
    with LocalSite() as site:
        async with ProfileManager() as manager:
            profile = await manager.open("tutorial", create=True)
            async with Toolbox(profile.session) as tools:
                await tools.run("open_url", {"url": f"{site.url}/shop"})
                page = await tools.run("read_page")

                print(page.result["title"])
                for element in page.result["elements"][:5]:
                    print(element["id"], element["role"], element["name"])

                input("Press Enter to close the browser. ")


asyncio.run(main())
```

A browser window opens with a small shop, and the program prints:

```text
Little Shop
1 link Cart (0)
2 textbox Search products
3 button Search
4 button Add Blue Kettle to cart
5 button Add Red Mug to cart
```

What the parts do:

- **`LocalSite`** starts the practice pages on your PC. You do not need it for real websites.
- **`ProfileManager`** opens a separate browser profile. It does not touch your normal browser window, and it remembers its own logins.
- **`Toolbox`** holds the tools. `tools.run(name, values)` runs one of them.
- **The number** in front of each element is its ID. You use it to click or type.

## 3. Find something and click it

You rarely need the whole list. `find_element` looks for one name:

```python
import asyncio

from webhand import ProfileManager
from webhand.testsite import LocalSite
from webhand.tools import Toolbox


async def main():
    with LocalSite() as site:
        async with ProfileManager() as manager:
            profile = await manager.open("tutorial", create=True)
            async with Toolbox(profile.session) as tools:
                await tools.run("open_url", {"url": f"{site.url}/shop"})

                found = await tools.run("find_element", {"text": "Add Red Mug to cart"})
                button = found.result["elements"][0]
                clicked = await tools.run("click", {"element_id": button["id"]})
                print(clicked.success, clicked.result["effects"])

                waited = await tools.run("wait_for", {"text": "Cart (1)"})
                print("In the cart:", waited.success)


asyncio.run(main())
```

```text
True ['page_changed']
In the cart: True
```

IDs belong to the page as it is now. After the page changes, find the element again instead of reusing an old ID.

## 4. Fill in a form

Sending a form is an action that Webhand never does without permission. You decide with a function that gets the question and returns `True` or `False`:

```python
import asyncio

from webhand import ProfileManager
from webhand.testsite import LocalSite
from webhand.tools import Toolbox


async def ask(request):
    print(f"May I {request.action} {request.target}?")
    for detail in request.details:
        print("  ", detail)
    return input("Type yes to allow: ") == "yes"


async def main():
    with LocalSite() as site:
        async with ProfileManager() as manager:
            profile = await manager.open("tutorial", create=True)
            async with Toolbox(profile.session, approver=ask) as tools:

                async def find(name):
                    found = await tools.run("find_element", {"text": name})
                    return found.result["elements"][0]["id"]

                await tools.run("open_url", {"url": f"{site.url}/form"})
                await tools.run(
                    "type_text", {"element_id": await find("Full name"), "text": "Asha Rao"}
                )
                await tools.run(
                    "select_option", {"element_id": await find("Country"), "option": "India"}
                )
                sent = await tools.run("click", {"element_id": await find("Submit form")})

                print("Sent:", sent.success)
                print("Name received:", [form["name"] for form in site.submissions])


asyncio.run(main())
```

Type `yes`, and the form is sent:

```text
May I click button "Submit form"?
   Full name: Asha Rao
   Email: old@example.com
   Country: India
   Reference: fixed
Sent: True
Name received: ['Asha Rao']
```

Run it again and type `no`. The form is not sent, and `sent.error.code` is `not_approved`. If you leave out `approver`, every such action is refused.

## 5. Handle problems

A tool that fails does not raise an exception. Check `success` before you use `result`:

```python
import asyncio

from webhand import ProfileManager
from webhand.testsite import LocalSite
from webhand.tools import Toolbox


async def main():
    with LocalSite() as site:
        async with ProfileManager() as manager:
            profile = await manager.open("tutorial", create=True)
            async with Toolbox(profile.session) as tools:
                await tools.run("open_url", {"url": f"{site.url}/form"})

                found = await tools.run("find_element", {"text": "Telephone"})
                if not found.success:
                    print(found.error.code, "-", found.error.message)

                found = await tools.run("find_element", {"text": "Password"})
                password = found.result["elements"][0]["id"]
                typed = await tools.run("type_text", {"element_id": password, "text": "abc"})
                print(typed.error.code, "-", typed.error.message)


asyncio.run(main())
```

```text
not_found - No element has this name.
needs_user - Passwords, codes and card details must be typed by the user.
```

The second one is on purpose: Webhand never types into password, code or card fields. Pause your program there and fill them in yourself.

| Code | What to do |
|---|---|
| `not_found` | Check the name, or use `read_page` to see what is there |
| `stale_element`, `unknown_element` | The page has changed; find the element again |
| `timeout` | The page was too slow; use `wait_for`, or try again |
| `form_incomplete` | A required field is empty or wrong |
| `needs_user` | You must do this step yourself |
| `needs_approval`, `not_approved` | There was no `approver`, or it did not return `True` |
| `stopped` | You stopped it; call `tools.stop.resume()` to go on |

## 6. Save a price list

Now something useful. This program reads every product with its price and saves a file that opens in Excel:

```python
import asyncio
import csv
import re

from webhand import ProfileManager
from webhand.testsite import LocalSite
from webhand.tools import Toolbox


async def main():
    with LocalSite() as site:
        async with ProfileManager() as manager:
            profile = await manager.open("tutorial", create=True)
            async with Toolbox(profile.session) as tools:
                await tools.run("open_url", {"url": f"{site.url}/shop"})
                page = await tools.run("read_page", {"whole_page": True})

    products = []
    for element in page.result["elements"]:
        button = re.fullmatch(r"Add (.+) to cart", element["name"])
        if button:
            name = button[1]
            price = re.search(rf"{re.escape(name)}: Rs (\d+)", page.result["page_text"])
            products.append((name, int(price[1])))

    products.sort(key=lambda product: product[1])
    with open("prices.csv", "w", newline="", encoding="utf-8-sig") as file:
        csv.writer(file).writerows([("Product", "Price"), *products])

    print(len(products), "products saved")
    print("Cheapest:", *products[0])


asyncio.run(main())
```

```text
8 products saved
Cheapest: Red Mug 250
```

`whole_page` also lists elements that you would have to scroll to.

## 7. Let the agent do it

Until now you wrote every step. The agent finds the steps itself. It needs a local model:

1. Install [LM Studio](https://lmstudio.ai) and download `qwen/qwen3-vl-8b` in it. The model needs about 8 GB of graphics memory.
2. Turn on LM Studio's local server.

```python
import asyncio

from webhand import ProfileManager
from webhand.agent import Agent, AgentSettings
from webhand.testsite import LocalSite
from webhand.tools import Toolbox


async def approve(request):
    print(f"May I {request.action} {request.target}?", *request.details)
    return input("Type yes to allow: ") == "yes"


async def ask(question):
    return input(f"{question} ")


def show(step):
    print(step.number, step.tool, step.outcome)


async def main():
    with LocalSite() as site:
        async with ProfileManager() as manager:
            profile = await manager.open("tutorial", create=True)
            async with Toolbox(profile.session, approver=approve) as tools:
                await tools.run("open_url", {"url": f"{site.url}/shop"})
                async with Agent(tools, AgentSettings(), ask=ask, on_step=show) as agent:
                    result = await agent.run("Add the Red Mug and the Steel Bottle to the cart")
                    print(result.status, "-", result.answer)


asyncio.run(main())
```

With `qwen/qwen3-vl-8b` it printed this. The wording can differ on your PC:

```console
1 click ok; changed: page_changed
2 click ok; changed: page_changed
3 finish finished
done - The Red Mug and the Steel Bottle have been added to the cart.
```

The first run is slow, because the model has to load. `result.status` is `done` when the task is finished. Other results are for example `not_approved`, `needs_user`, `failed`, `step_limit` and `time_limit`.

Write goals the way you would explain them to a person:

- **Good:** "Add the Red Mug to the cart", "Find the opening hours on Sunday"
- **Too vague:** "Do my shopping"

Give one task at a time, and check the result when it matters. Small models make mistakes.

## 8. Use it on a real website

Remove `LocalSite` and open the real address:

```python
import asyncio

from webhand import ProfileManager
from webhand.tools import Toolbox


async def main():
    async with ProfileManager() as manager:
        profile = await manager.open("tutorial", create=True)
        async with Toolbox(profile.session) as tools:
            opened = await tools.run("open_url", {"url": "https://example.com"})
            print(opened.result["title"])


asyncio.run(main())
```

```text
Example Domain
```

- **Logins:** open the profile, log in yourself in its window, and it stays logged in for the next run.
- **Slow pages:** use `wait_for` with a text you expect before you read or click.
- **CAPTCHAs:** Webhand does not solve them. Do it yourself, then go on.
- **Rules:** check that the website allows automation, and do not send many requests in a short time.

## 9. If something does not work

| Problem | Solution |
|---|---|
| The profile is already in use | Close the browser window that Webhand opened earlier, or use another profile name |
| No browser is found | Install Chrome or Edge in the normal way |
| The agent cannot reach the model | Turn on the local server in LM Studio |
| The model does not load or is very slow | Close other programs that use the graphics card |
| You want to start fresh | `await manager.delete("tutorial", confirm=True)` removes the profile and its logins |

Next: the [Python guide](PYTHON.md) lists all tools and settings, and the [examples](../examples) show the real mouse and calls from other programs. Still stuck? [Open an issue](https://github.com/vinaypant33/webhand/issues).
