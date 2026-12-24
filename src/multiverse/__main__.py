"""Give the agent a goal in the terminal: python -m multiverse "your goal"."""

from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import replace

from multiverse.agent import Agent, AgentResult, AgentSettings, Step
from multiverse.errors import MultiverseError
from multiverse.profiles import ProfileManager
from multiverse.safety import ApprovalRequest
from multiverse.tools import Toolbox
from multiverse.vision import VisionSettings


async def _read_line(prompt: str) -> str | None:
    try:
        return (await asyncio.to_thread(input, prompt)).strip()
    except EOFError:
        return None


async def approve(request: ApprovalRequest) -> bool:
    print(f"\nMay I {request.action} {request.target}?\n  Why I ask: {request.reason}")
    print(f"  Page: {request.page_url}")
    for detail in request.details:
        print(f"  {detail}")
    return (await _read_line('Type "yes" to allow this: ') or "").casefold() == "yes"


async def ask(question: str) -> str | None:
    return await _read_line(f"\n{question}\nYour answer (press Enter to continue): ")


def show(step: Step) -> None:
    print(f"{step.number:>3}. {step.note}\n     {step.tool}: {step.outcome[:160]}")


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="multiverse", description="Control a browser with words.")
    parser.add_argument("goal", nargs="?", help="what to do; without it, you are asked")
    parser.add_argument("--url", help="page to start on")
    parser.add_argument("--profile", default="agent", help="browser profile (default: agent)")
    parser.add_argument("--model", help="local model to use")
    parser.add_argument(
        "--vision", action="store_true", help="allow the real mouse if a normal click fails"
    )
    return parser.parse_args()


async def _run(options: argparse.Namespace) -> int:
    settings, vision = AgentSettings.from_environment(), VisionSettings.from_environment()
    if options.model:
        settings, vision = (replace(item, model=options.model) for item in (settings, vision))
    result: AgentResult | None = None
    async with ProfileManager() as manager:
        if options.profile not in {profile.name for profile in manager.list()}:
            manager.create(options.profile)
        profile = await manager.open(options.profile)
        async with (
            Toolbox(
                profile.session, approver=approve, vision=vision if options.vision else None
            ) as tools,
            Agent(tools, settings, ask=ask, on_step=show) as agent,
        ):
            if options.vision:
                print(f"To stop, move the mouse or press {vision.stop_hotkey}.")
            if options.url:
                opened = await tools.run("open_url", {"url": options.url})
                if not opened.success:
                    print(opened.error.message)
                    return 1
            goal = options.goal
            while True:
                goal = goal or await _read_line("\nWhat should I do? (press Enter to quit) ")
                if not goal:
                    break
                tools.stop.resume()
                result = await agent.run(goal)
                print(f"\n{result.status}: {result.answer}")
                print(f"{len(result.steps)} steps, {result.seconds:.0f} seconds")
                goal = None
    return 0 if result is None or result.success else 1


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    try:
        sys.exit(asyncio.run(_run(_arguments())))
    except (MultiverseError, ValueError) as error:
        sys.exit(str(error))
    except KeyboardInterrupt:
        sys.exit("Stopped.")


if __name__ == "__main__":
    main()
