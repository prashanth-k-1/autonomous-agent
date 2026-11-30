import pytest

from agent import executor as ex


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch):
    monkeypatch.setattr(ex, "BACKOFF_SECONDS", 0)


def test_success():
    r = ex.Executor().run("calculator", {"expression": "2*21"})
    assert (r.output, r.is_error, r.attempts) == ("42", False, 1)


def test_transient_failure_is_retried_then_recovers():
    retries = []
    inj = ex.FailureInjector("calculator", "timeout", times=1)
    r = ex.Executor(injector=inj, on_retry=lambda *a: retries.append(a)).run("calculator", {"expression": "1+1"})
    assert r.output == "2" and not r.is_error and r.attempts == 2
    assert len(retries) == 1


def test_persistent_failure_is_reported_to_llm_not_raised():
    inj = ex.FailureInjector("calculator", "timeout")  # 3 failures > 2 retries
    e = ex.Executor(injector=inj)
    r = e.run("calculator", {"expression": "1+1"})
    assert r.is_error and r.attempts == 3 and "gave up" in r.output
    assert e.run("calculator", {"expression": "1+1"}).output == "2"  # works on the next call


def test_garbage_mode_returns_unexpected_output_once():
    e = ex.Executor(injector=ex.FailureInjector("calculator", "garbage"))
    first = e.run("calculator", {"expression": "1+1"})
    assert not first.is_error and "corrupted" in first.output
    assert e.run("calculator", {"expression": "1+1"}).output == "2"


def test_bad_input_is_not_retried():
    r = ex.Executor().run("calculator", {"expression": "1 +"})
    assert r.is_error and r.attempts == 1 and "ValueError" in r.output


@pytest.mark.parametrize("name,args", [("nope", {}), ("calculator", {}), ("calculator", {"expression": 5})])
def test_unknown_tool_or_bad_args(name, args):
    assert ex.Executor().run(name, args).is_error


def test_user_can_decline_code():
    r = ex.Executor(confirm=lambda *a: False).run("run_python", {"code": "print(1)"})
    assert r.is_error and "declined" in r.output


def test_injector_parse():
    assert ex.FailureInjector.parse(None) is None
    inj = ex.FailureInjector.parse("fetch_url:garbage")
    assert (inj.tool, inj.mode) == ("fetch_url", "garbage")
    with pytest.raises(ValueError):
        ex.FailureInjector.parse("not_a_tool")
