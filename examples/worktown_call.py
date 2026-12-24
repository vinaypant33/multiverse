"""How another program, such as Worktown, uses Multiverse. No extra packages needed.

Turn on "Allow other programs" in the settings of Multiverse first.
"""

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

ADDRESS = "http://127.0.0.1:18230"
TOKEN = (Path.home() / ".multiverse" / "api_token.txt").read_text("ascii").strip()


def call(method: str, path: str, body: dict | None = None) -> dict:
    request = urllib.request.Request(
        ADDRESS + path,
        method=method,
        data=json.dumps(body or {}).encode() if method == "POST" else None,
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise SystemExit(json.load(error)["error"]) from error


def main() -> None:
    task_id = call(
        "POST",
        "/tasks",
        {
            "goal": "What is this page about?",
            "url": "https://example.com",
            "profile": "agent",
            "source": "worktown",
        },
    )["task_id"]
    while True:
        task = call("GET", f"/tasks/{task_id}")
        for item in task["waiting"]:
            print(f"\n{item['text']}\n  {item['reason']}", *item["details"], sep="\n  ")
            if item["kind"] == "approval":
                allow = input('Type "yes" to allow this: ').strip().lower() == "yes"
                call("POST", f"/approvals/{item['id']}", {"allow": allow})
            else:
                call("POST", f"/approvals/{item['id']}", {"answer": input("Your answer: ")})
        if task["status"] != "running":
            print(task["status"], "-", task["answer"])
            return
        time.sleep(0.5)


if __name__ == "__main__":
    main()
