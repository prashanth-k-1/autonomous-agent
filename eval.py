"""Self-evaluation: run the agent on synthetic goals and score each run with automatic checks.

    python eval.py            # run all scenarios
    python eval.py itinerary  # run one

Each run's trace, transcript and report are copied to samples/<scenario>/,
and a scorecard is written to samples/EVAL_RESULTS.md.
"""

import json
import shutil
import sys
from pathlib import Path

from dotenv import load_dotenv

from main import build_agent

SCENARIOS = {
    "research": dict(
        goal="Research and summarize the top 3 developments in open-source AI agents from the last week. "
             "Cite a source URL for each.",
        inject="web_search:timeout",
        expect_issue=True,
    ),
    "itinerary": dict(
        goal="Plan a 3-day itinerary in Lisbon for a solo traveler who loves food and history, with a budget "
             "of 400 EUR excluding flights and hotel. Include a cost breakdown and prove it stays within budget.",
        inject="web_search:garbage",
        expect_issue=True,
    ),
    "data-analysis": dict(
        goal="Generate a realistic synthetic dataset of 90 days of daily sales for a small coffee shop, save it "
             "as sales.csv, then analyse it: weekday vs weekend averages, best and worst day, and the overall trend. "
             "Double-check the weekday-vs-weekend percentage difference independently with the calculator, "
             "and save the findings as findings.md.",
        inject=None,
        expect_issue=False,
    ),
}


def score(report, tracer, expect_issue: bool) -> dict[str, bool]:
    plan = next((e for e in tracer.events if e["kind"] == "plan"), None)
    tools_used = {e["tool"] for e in tracer.events if e["kind"] == "tool"}
    return {
        "plan made before acting (>=2 steps)": bool(plan and len(plan["plan"]["steps"]) >= 2),
        ">=2 distinct tools used": len(tools_used) >= 2,
        "injected failure hit and reported": (any("[injected]" in e.get("output", "") or "corrupted" in e.get("output", "")
                                                  for e in tracer.events) and bool(report.issues))
                                             if expect_issue else True,
        "deliverable produced": len(report.final_answer.strip()) > 100,
        "no failed steps left unexplained": all(s.outcome != "failed" for s in report.steps) or bool(report.issues),
    }


def main() -> None:
    load_dotenv()
    names = sys.argv[1:] or list(SCENARIOS)
    out = Path("samples")
    for name in names:
        sc = SCENARIOS[name]
        print(f"\n{'#' * 70}\n# Scenario: {name}\n{'#' * 70}")
        agent, tracer = build_agent(sc["goal"], sc["inject"], auto=True, max_turns=30)
        try:
            report = agent.run(sc["goal"])
            checks = score(report, tracer, sc["expect_issue"])
        except Exception as e:  # keep evaluating other scenarios
            tracer.event("error", f"Run crashed: {e}")
            checks = {"run completed": False}
        finally:
            tracer.close()
        dest = out / name
        shutil.rmtree(dest, ignore_errors=True)
        shutil.copytree(tracer.run_dir, dest)
        (dest / "score.json").write_text(json.dumps({"inject": sc["inject"], "checks": checks}, indent=2))
        print(f"\nScore for {name}: {sum(checks.values())}/{len(checks)}")
    write_scorecard(out)


def write_scorecard(out: Path) -> None:
    """Build the table from every scenario's saved score, so re-running one keeps the others."""
    rows = ["| Scenario | Injected failure | Checks |", "|---|---|---|"]
    for name in SCENARIOS:
        f = out / name / "score.json"
        if not f.exists():
            continue
        s = json.loads(f.read_text())
        detail = "<br>".join(f"{'✅' if ok else '❌'} {c}" for c, ok in s["checks"].items())
        rows.append(f"| {name} | {s['inject'] or '-'} | {sum(s['checks'].values())}/{len(s['checks'])}<br>{detail} |")
    (out / "EVAL_RESULTS.md").write_text("# Self-evaluation results\n\n" + "\n".join(rows) + "\n")
    print(f"\nScorecard written to {out / 'EVAL_RESULTS.md'}")


if __name__ == "__main__":
    main()
