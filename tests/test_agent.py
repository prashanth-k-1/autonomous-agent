"""Agent loop tests with a scripted fake LLM, so they run offline and for free."""

import pytest

from agent import executor as ex
from agent.core import Agent, to_markdown
from agent.llm import ToolCall, Turn
from agent.schemas import Issue, Plan, PlanStep, Report, StepResult
from agent.trace import Tracer

PLAN = Plan(understanding="add numbers", assumptions=["integers"], success_criteria="correct sum",
            steps=[PlanStep(id=1, action="compute", tool="calculator", expected_output="a number")])
REPORT = Report(goal="g", summary="s", final_answer="**42**", sources=[], confidence="high", limitations=[],
                steps=[StepResult(step_id=1, what_was_done="computed", tools_used=["calculator"],
                                  outcome="recovered", why="needed math")],
                issues=[Issue(problem="calculator timed out", recovery="retried")])


def calls(*cs):
    return Turn(text="Step 1", thoughts=["thinking..."], calls=[ToolCall(f"id{i}", n, a) for i, (n, a) in enumerate(cs)],
                finish="STOP", model="fake")


def done(text, finish="STOP"):
    return Turn(text=text, thoughts=[], calls=[], finish=finish, model="fake")


class FakeLLM:
    """Plays back scripted turns and records everything the agent sends."""

    def __init__(self, turns):
        self.turns, self.sent = list(turns), []
        self._structured = iter([PLAN, REPORT])

    def structured(self, prompt, schema):
        return next(self._structured), ["planning thoughts"]

    def chat(self, system, tool_defs):
        return self

    def send(self, message):
        self.sent.append(message)
        return self.turns.pop(0)


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch):
    monkeypatch.setattr(ex, "BACKOFF_SECONDS", 0)


def make_agent(tmp_path, turns, injector=None):
    llm = FakeLLM(turns)
    return Agent(llm, ex.Executor(injector=injector), Tracer(tmp_path, color=False)), llm


def test_full_run_plans_calls_tools_and_reports(tmp_path):
    agent, llm = make_agent(tmp_path, [calls(("calculator", {"expression": "40+2"})), done("The answer is 42.")])
    report = agent.run("what is 40+2?")
    result = llm.sent[1][0]
    assert (result.call.name, result.output, result.is_error) == ("calculator", "42", False)
    assert report.final_answer == "**42**"
    assert (tmp_path / "report.json").exists() and (tmp_path / "trace.jsonl").exists()
    kinds = [e["kind"] for e in agent.tracer.events]
    assert kinds.index("plan") < kinds.index("tool") < kinds.index("result")


def test_failed_tool_is_sent_back_as_error_so_llm_can_recover(tmp_path):
    agent, llm = make_agent(tmp_path, [
        calls(("calculator", {"expression": "1+1"})),
        calls(("calculator", {"expression": "1+1"})),  # the LLM decides to retry
        done("2"),
    ], injector=ex.FailureInjector("calculator", "timeout"))
    assert agent.execute("g", PLAN) == "2"
    first, second = llm.sent[1][0], llm.sent[2][0]
    assert first.is_error and "TOOL FAILED" in first.output
    assert not second.is_error and second.output == "2"
    assert [e["kind"] for e in agent.tracer.events].count("retry") == 2


def test_parallel_tool_calls_all_get_results(tmp_path):
    agent, llm = make_agent(tmp_path, [
        calls(("calculator", {"expression": "1+1"}), ("calculator", {"expression": "2+2"})), done("ok")])
    agent.execute("g", PLAN)
    assert [o.output for o in llm.sent[1]] == ["2", "4"]


def test_max_tokens_asks_model_to_continue(tmp_path):
    agent, llm = make_agent(tmp_path, [done("part 1", finish="MAX_TOKENS"), done("part 2")])
    assert agent.execute("g", PLAN) == "part 2"
    assert llm.sent[1] == "Continue."


def test_blocked_response_is_reported_not_hidden(tmp_path):
    agent, _ = make_agent(tmp_path, [done("", finish="SAFETY")])
    assert "SAFETY" in agent.execute("g", PLAN)
    assert any(e["kind"] == "error" for e in agent.tracer.events)


def test_malformed_tool_call_is_retried(tmp_path):
    agent, llm = make_agent(tmp_path, [done("", finish="MALFORMED_FUNCTION_CALL"), done("fixed")])
    assert agent.execute("g", PLAN) == "fixed"
    assert "malformed" in llm.sent[1]


def test_turn_limit_stops_runaway_loops(tmp_path):
    agent, _ = make_agent(tmp_path, [calls(("calculator", {"expression": "1"}))] * 3)
    agent.max_turns = 3
    assert "turn limit" in agent.execute("g", PLAN)


def test_markdown_report_has_all_sections():
    md = to_markdown(REPORT)
    for heading in ("## Summary", "## Result", "## Steps taken", "## Issues and recoveries", "## Sources"):
        assert heading in md
    assert "calculator timed out" in md
