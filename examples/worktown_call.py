import json
import time
import urllib.error
import urllib.request
from pathlib import Path

ADDRESS = "http://127.0.0.1:18230"
TOKEN = (Path.home() / ".multiverse" / "api_token.txt").read_text("ascii").strip()


def call(path, body=None):
    request = urllib.request.Request(
        ADDRESS + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise SystemExit(json.load(error)["error"]) from error


def answer(question):
    print(f"\n{question['text']}", question["reason"], *question["details"], sep="\n")
    if question["kind"] == "approval":
        reply = {"allow": input("Type yes to allow: ").strip().lower() == "yes"}
    else:
        reply = {"answer": input("Your answer: ")}
    call(f"/approvals/{question['id']}", reply)


task = call("/tasks", {
    "goal": "What is this page about?",
    "url": "https://example.com",
    "profile": "agent",
    "source": "worktown",
})
while True:
    state = call(f"/tasks/{task['task_id']}")
    for question in state["waiting"]:
        answer(question)
    if state["status"] != "running":
        print(state["status"], "-", state["answer"])
        break
    time.sleep(0.5)
