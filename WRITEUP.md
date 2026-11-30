# Write-up

## Design decisions

**Plan → execute → report.** Planning and reporting are separate LLM calls with structured output (Pydantic `Plan` / `Report`), so the plan is always readable and the report always has the same fields. Execution is a tool-use loop, so the agent can react to what it finds. Each plan step states its *expected output*, and the agent checks every tool result against it. That's how it notices bad results, not only crashes.

**Errors are split between code and model.** The executor retries *transient* errors (timeouts, 5xx, 429) with backoff, since the model can't fix those. Everything else (bad input, crashing code, retries used up) goes back to the model as an error result with a "diagnose and recover" note. Nothing fails silently.

**Deliberate failure injection.** `--inject-failure tool:timeout` lasts longer than the retries, so the model must adapt. `tool:garbage` returns corrupted output *without* an error flag, which tests whether the agent checks results instead of trusting them.

**Few, general tools.** Web search, page fetch, calculator (AST-based, no `eval`), Python runner and file read/write cover research, planning and analysis goals.

**Free and swappable model.** It runs on Gemini's free tier, so anyone can run it at no cost. The model sits behind a two-method adapter (`agent/llm.py`), so tests use a scripted fake LLM and changing providers touches one file. When a model is busy or rate-limited, it falls back to the next one.

**Everything is traced.** Plan, reasoning, tool calls, results, errors and retries go to the console, a text log and JSONL. The report is written from that trace, so it can't claim work that never happened.

**Ambiguity.** The planner picks an interpretation and lists it as an assumption, which keeps runs hands-off and the choice visible.

## Limitations

- `run_python` is a subprocess with a timeout, not a real sandbox.
- `eval.py` checks structure, not accuracy, so I read the reports and spot-checked facts by hand. In one early run the agent got €290 and €285 for the same budget and called both "verified". I added an instruction to resolve disagreeing results, but an automatic judge would be more reliable.
- Free-tier limits force mid-run switches to smaller models, so quality varies between runs. Free search is rate-limited too.
- One agent with a linear context; very long tasks would fill it.

## With more time

1. Real sandboxing for code (Docker) so `--auto` is safe for any goal.
2. LLM-as-judge evaluation of accuracy and sourcing over a larger set of goals.
3. A `revise_plan` tool so plan changes become structured events.
4. Parallel sub-agents for research, plus context compaction for long runs.
5. Ask the user when a goal is too ambiguous to assume safely.
