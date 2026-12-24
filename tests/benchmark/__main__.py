"""Measure the agent with the real local model, in a hidden browser.

    python -m tests.benchmark [--fresh | --held-out] [--only NAME] [--part 1/2] [--steps] [--model MODEL]
"""

import argparse
import asyncio
import json
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

from multiverse.agent import AgentSettings
from multiverse.evaluation import run_task
from multiverse.evaluation.heldout import HELD_OUT
from multiverse.profiles import ProfileManager
from multiverse.safety import StopController
from multiverse.testsite import LocalSite
from multiverse.vision import VisionSettings

from ..hidden_desktop import HiddenDesktop
from .tasks import FRESH, TASKS


async def run_hidden(task, session, site, settings, folder):
    """With the vision fallback, but without the real mouse."""
    stop = StopController()
    vision = HiddenDesktop(
        replace(VisionSettings.from_environment(), model=settings.model), stop, folder / "f.jsonl"
    )
    return await run_task(task, session, site, settings, stop=stop, vision=vision)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", action="append", default=[])
    parser.add_argument("--fresh", action="store_true", help="tasks never used for tuning")
    parser.add_argument("--held-out", action="store_true", help="the 50 tasks for new models")
    parser.add_argument("--part", help="for example 1/2: only the first half")
    parser.add_argument("--steps", action="store_true")
    parser.add_argument("--model")
    options = parser.parse_args()
    settings = AgentSettings.from_environment()
    if options.model:
        settings = replace(settings, model=options.model)
    chosen = HELD_OUT if options.held_out else FRESH if options.fresh else TASKS
    tasks = [task for task in chosen if not options.only or task.name in options.only]
    if options.part:
        part, parts = map(int, options.part.split("/"))
        tasks = tasks[part - 1 :: parts]
    totals = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, LocalSite() as site:
        async with ProfileManager(Path(folder)) as manager:
            manager.create("test")
            session = (await manager.open("test", headless=True)).session
            for task in tasks:
                started = time.monotonic()
                good, result, run = await run_hidden(task, session, site, settings, Path(folder))
                if result.status == "error" and not result.steps:
                    sys.exit(f"Stopped, because this is no result: {result.answer}")
                totals.append((good, result))
                print(
                    f"{'PASS' if good else 'FAIL'}  {task.name:<26} {result.status:<13}"
                    f"{len(result.steps):>3} steps {time.monotonic() - started:5.1f} s"
                    f"  {result.answer[:110]}",
                    flush=True,
                )
                if options.steps or not good:
                    for step in result.steps:
                        print(f"        {step.number}. ({step.note[:260]}) {step.tool} "
                              f"{json.dumps(step.arguments, ensure_ascii=False)[:120]}"
                              f" -> {step.outcome[:150]}")
                    print(f"        saved={run.saved} sent={run.submissions} "
                          f"approvals={[item.target for item in run.approvals]}")
    passed = sum(good for good, _ in totals)
    steps = [step for _, result in totals for step in result.steps]
    actions = [step for step in steps if step.method_used != "none"]
    vision = sum(step.method_used == "vision" for step in actions)
    seconds = sum(result.seconds for _, result in totals)
    print(f"\nSuccess rate   {passed}/{len(totals)} ({passed / len(totals):.0%})")
    print(f"Average steps  {len(steps) / len(totals):.1f}")
    print(f"Fallback rate  {vision}/{len(actions)} actions ({vision / max(1, len(actions)):.0%})")
    print(f"Time           {seconds / len(totals):.1f} s per task, "
          f"{seconds / max(1, len(steps)):.1f} s per step")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())
