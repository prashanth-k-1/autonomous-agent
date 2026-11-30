# Autonomous Planning Agent

A small but complete agentic AI system. You give it a high-level goal in plain English. It:

1. **Plans**: breaks the goal into steps, names the tool for each step and what success looks like, and lists its assumptions. The plan is printed before anything runs.
2. **Executes**: works through the plan with real tools (web search, web page fetching, a calculator, a Python runner and files), checking each result against the plan.
3. **Self-corrects**: when a tool fails or returns something unexpected, it diagnoses the problem and retries, switches tools, or changes the plan.
4. **Reports**: writes a structured report (`report.json` + `report.md`) of what it did, why, what went wrong and how it recovered.

All decisions come from the LLM (Google Gemini, free tier). There are no hard-coded answers, rules or datasets. Data is fetched live at run time. **Everything is free**: Gemini's free API tier, with Google Search through Gemini plus keyless search engines as backup.

![Architecture](docs/architecture.png)

(Also as vector: [`docs/architecture.svg`](docs/architecture.svg).)

## Installation

Requires **Python 3.10+** and a **free Gemini API key** from [aistudio.google.com/apikey](https://aistudio.google.com/apikey) (sign in with a Google account, click *Create API key*; no billing needed).

```bash
git clone <repo-url> autonomous-agent
cd autonomous-agent
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then set GEMINI_API_KEY=... in .env
```

## Run

```bash
python main.py "Plan a 3-day itinerary in Lisbon for a food lover with a 400 EUR budget"
```

The agent asks before running any Python code it wrote. Add `--auto` to skip the prompt.

**Show recovery from a deliberately broken tool:**

```bash
# web_search times out on every retry of its first call, so the agent must adapt
python main.py --auto --inject-failure web_search:timeout "Summarize this week's top 3 developments in open-source AI agents"

# the calculator returns corrupted output once, so the agent must notice the result is wrong
python main.py --auto --inject-failure calculator:garbage "What is the monthly payment on a 20000 USD loan at 7% over 5 years? Use the calculator."
```

| Option | Meaning |
|---|---|
| `--auto` | Run generated Python without asking |
| `--inject-failure TOOL[:MODE]` | Break a tool on purpose. TOOL is one of `web_search`, `calculator`, `fetch_url`, `run_python`, `read_file`, `write_file`. MODE is `timeout` (default) or `garbage` |
| `--max-turns N` | Cap on execution turns (default 30) |

Each run writes to `runs/<timestamp>-<goal>/`:

| File | Contents |
|---|---|
| `transcript.log` | Human-readable trace: plan, reasoning, tool calls, results, errors, retries |
| `trace.jsonl` | The same events as JSON, one per line, with timings |
| `report.json` / `report.md` | Final structured report |

Files the agent creates (CSV files, notes) go to `workspace/`.

## Tests and self-evaluation

```bash
pytest                 # 35 offline tests (no API key needed): tools, retries, model fallback, failure injection, agent loop with a fake LLM
python eval.py         # runs 3 real scenarios, scores each with automatic checks, saves transcripts to samples/
```

`eval.py` scenarios (synthetic goals, with no provided dataset):

| Scenario | Tools it needs | Injected failure |
|---|---|---|
| `research`: top 3 open-source AI agent developments this week | web_search, fetch_url | `web_search:timeout` |
| `itinerary`: 3-day Lisbon trip within 400 EUR | web_search, calculator / run_python | `web_search:garbage` |
| `data-analysis`: generate and analyse 90 days of coffee-shop sales, check the headline number | run_python, calculator, write_file | none |

Results and full transcripts are in [`samples/`](samples/); the scorecard is in [`samples/EVAL_RESULTS.md`](samples/EVAL_RESULTS.md).

## How it works

| Part | File | Role |
|---|---|---|
| CLI | `main.py` | Parses the goal and flags, wires the parts together |
| LLM adapter | `agent/llm.py` | Wraps Gemini behind two methods (`structured`, `chat().send`). Falls through a list of free models on rate limits. Swapping providers means changing only this file |
| Planner | `agent/core.py` → `Agent.plan` | Gemini with a JSON schema returns a validated `Plan` (Pydantic) |
| Execution loop | `agent/core.py` → `Agent.execute` | Gemini with function calling. Failed tool results go back as errors with a prompt to diagnose and recover |
| Executor | `agent/executor.py` | Checks arguments, retries transient errors with backoff (2 retries), injects test failures, asks approval for code |
| Tools | `agent/tools.py` | `web_search` (Google Search grounding, with free keyless engines as fallback), `fetch_url`, `calculator` (safe AST, no `eval`), `run_python` (60s timeout), `read_file`/`write_file` (locked to `workspace/`) |
| Reporter | `agent/core.py` → `Agent.report` | Gemini with a JSON schema turns the full trace into a `Report` |
| Tracer | `agent/trace.py` | Colored console, `transcript.log`, `trace.jsonl` |
| Schemas | `agent/schemas.py` | `Plan` and `Report` models |

## Assumptions, mock data and simulated parts

- **No dataset is used.** Research and travel data come from live web search and page fetches. The data-analysis scenario has the agent *generate* its own synthetic data, which the goal asks for openly.
- **Failure injection is simulated** on purpose (`FailureInjector` in `agent/executor.py`). It's the only fake behaviour, it's off by default, and the trace always marks it `[injected]`. Real failures (network errors, HTTP errors, code that crashes) go through the same path.
- **Web search** uses Google Search through Gemini's grounding feature (included in the free tier). If that's rate-limited, it falls back to free keyless engines (Bing, DuckDuckGo, Brave and others, via the `ddgs` package), which often throttle automated traffic. Every result says which engine it came from.
- **Models:** by default it tries `gemini-4-hydrogen` (the strongest free model), then `gemini-3.8-flash` and other free flash models when one is overloaded (503) or rate-limited (429). If all are busy it waits 20s, then 40s, and tries again. Every switch and wait appears in the trace. Override the list with `GEMINI_MODELS` in `.env`.
- **Ambiguous goals** aren't sent back to the user. The planner chooses a reasonable meaning and writes it under *assumptions*, which keeps the agent autonomous. See [WRITEUP.md](WRITEUP.md).

## Safety

- File tools can't leave `workspace/`.
- Generated Python needs your approval unless you pass `--auto`. It runs as a normal process with a 60s timeout, which is **not** a full sandbox, so use `--auto` only on goals you trust.
- Text from web pages is treated as data, never as instructions (stated in the system prompt).
- Turn limits, a size limit on tool output, and API retries with model fallback keep runs bounded.

See [WRITEUP.md](WRITEUP.md) for design decisions, limitations and next steps.
