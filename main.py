"""CLI entry point.

    python main.py "Plan a 3-day trip to Lisbon on a 400 EUR budget"
    python main.py --inject-failure fetch_url:timeout "..."
"""

import argparse
import datetime as dt
import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv

from agent.core import Agent, AgentError
from agent.executor import Executor, FailureInjector
from agent.llm import GeminiLLM, LLMError
from agent.tools import TOOLS
from agent.trace import Tracer


def ask_before_running(tool: str, args: dict) -> bool:
    print("\n--- The agent wants to run this Python code ---\n" + args["code"] + "\n" + "-" * 47)
    return input("Run it? [y/N] ").strip().lower() == "y"


def build_agent(goal: str, inject: str | None, auto: bool, max_turns: int, runs_dir: Path = Path("runs")):
    slug = re.sub(r"[^a-z0-9]+", "-", goal.lower())[:40].strip("-")
    run_dir = runs_dir / f"{dt.datetime.now():%Y%m%d-%H%M%S}-{slug}"
    tracer = Tracer(run_dir)
    injector = FailureInjector.parse(inject)
    if injector:
        tracer.event("info", f"Failure injection ON: {injector.tool} will {injector.mode}")
    executor = Executor(injector=injector, confirm=None if auto else ask_before_running)
    llm = GeminiLLM(
        on_switch=lambda old, new, why: tracer.event("retry", f"Model {old} unavailable ({why}); now using {new}"),
        on_wait=lambda secs, why: tracer.event("retry", f"All models busy (last: {why}); waiting {secs}s"))
    tracer.event("info", f"Models: {', '.join(llm.models)}")
    return Agent(llm, executor, tracer, max_turns=max_turns), tracer


def main() -> int:
    load_dotenv()
    p = argparse.ArgumentParser(description="Autonomous planning agent")
    p.add_argument("goal", nargs="?", help="High-level goal in plain English")
    p.add_argument("--inject-failure", metavar="TOOL[:MODE]",
                   help=f"Deliberately break a tool. TOOL: {', '.join(TOOLS)}. MODE: timeout (default) or garbage")
    p.add_argument("--auto", action="store_true", help="Run Python code without asking first")
    p.add_argument("--max-turns", type=int, default=30, help="Max execution turns (default 30)")
    args = p.parse_args()

    if os.getenv("GEMINI_API_KEY", "your-key-here") == "your-key-here":
        print("Set GEMINI_API_KEY in .env (free key: https://aistudio.google.com/apikey). See README.", file=sys.stderr)
        return 1
    goal = args.goal or input("Goal: ").strip()
    if not goal:
        p.error("a goal is required")
    try:
        agent, tracer = build_agent(goal, args.inject_failure, args.auto, args.max_turns)
    except ValueError as e:
        p.error(str(e))

    try:
        report = agent.run(goal)
    except (LLMError, AgentError) as e:
        tracer.event("error", f"Run aborted: {e}")
        return 1
    finally:
        tracer.close()

    print("\n" + "=" * 60 + f"\n{report.summary}\n\nConfidence: {report.confidence}")
    print(f"Full report: {tracer.run_dir / 'report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
