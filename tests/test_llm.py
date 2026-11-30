"""Model fallback logic, tested with a fake Gemini client (no network)."""

from types import SimpleNamespace as NS

import pytest
from google.genai import errors

from agent import llm as llm_mod


def busy(code=503):
    return errors.APIError(code, {"error": {"code": code, "message": "busy", "status": "UNAVAILABLE"}})


def make(monkeypatch, behaviour):
    """behaviour: model -> list of outcomes ('ok' or an exception), consumed per call."""
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(llm_mod, "ROUND_WAITS", [0.01, 0.01, 0])
    events = []
    llm = llm_mod.GeminiLLM(models=["a", "b"], on_switch=lambda *a: events.append(("switch",) + a),
                            on_wait=lambda *a: events.append(("wait",) + a))

    def generate_content(model, contents, config):
        outcome = behaviour[model].pop(0)
        if outcome != "ok":
            raise outcome
        return NS(model=model)

    llm.client = NS(models=NS(generate_content=generate_content))
    return llm, events


def test_busy_model_falls_through_to_next(monkeypatch):
    llm, events = make(monkeypatch, {"a": [busy(503)], "b": ["ok"]})
    assert llm._generate("hi", None).model == "b"
    assert llm.model == "b" and events[0][0] == "switch"


def test_all_busy_waits_and_retries_from_the_top(monkeypatch):
    llm, events = make(monkeypatch, {"a": [busy(429), "ok"], "b": [busy(429)]})
    assert llm._generate("hi", None).model == "a"
    assert any(e[0] == "wait" for e in events)


def test_gives_up_after_all_rounds(monkeypatch):
    llm, _ = make(monkeypatch, {"a": [busy()] * 3, "b": [busy()] * 3})
    with pytest.raises(llm_mod.LLMError, match="No Gemini model available"):
        llm._generate("hi", None)


def test_real_errors_are_not_retried(monkeypatch):
    llm, _ = make(monkeypatch, {"a": [busy(400)], "b": ["ok"]})
    with pytest.raises(llm_mod.LLMError, match="400"):
        llm._generate("hi", None)


def test_tool_calls_without_signature_get_placeholder():
    from google.genai import types

    signed = types.Part(function_call=types.FunctionCall(name="a", args={}), thought_signature=b"real")
    unsigned = types.Part(function_call=types.FunctionCall(name="b", args={}))
    content = llm_mod.ensure_signatures(types.Content(role="model", parts=[signed, unsigned, types.Part(text="hi")]))
    assert content.parts[0].thought_signature == b"real"
    assert content.parts[1].thought_signature == llm_mod.PLACEHOLDER_SIGNATURE
    assert content.parts[2].thought_signature is None
