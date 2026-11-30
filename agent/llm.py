"""LLM adapter for Google Gemini (free tier).

The agent only uses two methods: `structured()` for the plan and report, and `chat().send()` for the
tool loop. Keeping the provider behind this small interface means it can be swapped, and faked in tests.
"""

import os
import time
from dataclasses import dataclass

from google import genai
from google.genai import errors, types

# Free Gemini models, best first. If one is busy or rate-limited, the next one is tried.
DEFAULT_MODELS = "gemini-4-hydrogen,gemini-3.8-flash,gemini-3.6-flash,gemini-3.5-flash,gemini-3.5-flash-lite"
BUSY_CODES = {429, 500, 503, 504}
ROUND_WAITS = [20, 40, 0]    # seconds to wait after each full round of busy models (last round: give up)
REQUEST_TIMEOUT_MS = 120_000
RETRY_BEST_AFTER = 60        # seconds before trying the preferred model again after a fallback


class LLMError(Exception):
    pass


@dataclass
class ToolCall:
    id: str | None
    name: str
    args: dict


@dataclass
class ToolOutput:
    call: ToolCall
    output: str
    is_error: bool


@dataclass
class Turn:
    text: str
    thoughts: list[str]
    calls: list[ToolCall]
    finish: str          # STOP, MAX_TOKENS, SAFETY, ...
    model: str


class GeminiLLM:
    def __init__(self, models: list[str] | None = None, on_switch=None, on_wait=None):
        self.models = models or [m.strip() for m in os.getenv("GEMINI_MODELS", DEFAULT_MODELS).split(",") if m.strip()]
        self.model = self.models[0]
        self.on_switch = on_switch or (lambda old, new, why: None)
        self.on_wait = on_wait or (lambda seconds, why: None)
        self._switched_at = 0.0
        # No SDK-level retries: a busy model is skipped straight away and the next one tried.
        self.client = genai.Client(http_options=types.HttpOptions(
            api_version="v1beta", timeout=REQUEST_TIMEOUT_MS, retry_options=types.HttpRetryOptions(attempts=1)))

    def _generate(self, contents, config) -> types.GenerateContentResponse:
        """Call the current model; on rate limits or overload, fall through to the next free model."""
        # Try the current model, then the next ones. If all are busy (free-tier per-minute limits),
        # wait and go round again from the top. After a fallback, the best model is tried again
        # once its per-minute limit has had time to reset.
        if self.model != self.models[0] and time.monotonic() - self._switched_at > RETRY_BEST_AFTER:
            self.model = self.models[0]
        last = None
        for round_no, wait in enumerate(ROUND_WAITS):
            order = self.models if round_no else self.models[self.models.index(self.model):]
            for model in order:
                try:
                    resp = self.client.models.generate_content(model=model, contents=contents, config=config)
                    if model != self.model:
                        self.on_switch(self.model, model, last)
                        self._switched_at = time.monotonic()
                    self.model = model
                    return resp
                except Exception as e:
                    if isinstance(e, errors.APIError):
                        if e.code not in BUSY_CODES | {404}:  # 404: model not offered on this key
                            raise LLMError(f"Gemini error {e.code}: {e.message}") from None
                        last = f"{model}: {e.code} {e.status}"
                    elif "Timeout" in type(e).__name__:
                        last = f"{model}: request timed out"
                    else:
                        raise
            if wait:
                self.on_wait(wait, last)
                time.sleep(wait)
        raise LLMError(f"No Gemini model available after retries (last: {last}). Wait a minute and run again.")

    def structured(self, prompt: str, schema):
        """Return (validated pydantic object, thought summaries)."""
        config = types.GenerateContentConfig(
            response_mime_type="application/json", response_schema=schema,
            thinking_config=types.ThinkingConfig(include_thoughts=True))
        resp = self._generate(prompt, config)
        thoughts = [p.text for p in _parts(resp) if p.thought and p.text]
        if isinstance(resp.parsed, schema):
            return resp.parsed, thoughts
        try:
            text = "".join(p.text for p in _parts(resp) if p.text and not p.thought)
            return schema.model_validate_json(text), thoughts
        except Exception as e:
            raise LLMError(f"Model did not return a valid {schema.__name__}: {e}") from None

    def chat(self, system: str, tool_defs: list[dict]) -> "GeminiChat":
        return GeminiChat(self, system, tool_defs)


class GeminiChat:
    def __init__(self, llm: GeminiLLM, system: str, tool_defs: list[dict]):
        self.llm, self.contents = llm, []
        decls = [types.FunctionDeclaration(name=t["name"], description=t["description"],
                                           parameters_json_schema=t["input_schema"]) for t in tool_defs]
        self.config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=decls)],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            thinking_config=types.ThinkingConfig(include_thoughts=True))

    def send(self, message: str | list[ToolOutput]) -> Turn:
        if isinstance(message, str):
            parts = [types.Part(text=message)]
        else:
            parts = [types.Part(function_response=types.FunctionResponse(
                id=o.call.id, name=o.call.name,
                response={"error": o.output} if o.is_error else {"result": o.output})) for o in message]
        self.contents.append(types.Content(role="user", parts=parts))

        resp = self.llm._generate(self.contents, self.config)
        cand = resp.candidates[0] if resp.candidates else None
        if cand is None or not cand.content or not cand.content.parts:
            reason = (cand and cand.finish_reason and cand.finish_reason.name) or \
                     (resp.prompt_feedback and str(resp.prompt_feedback.block_reason)) or "EMPTY"
            return Turn("", [], [], reason, self.llm.model)

        self.contents.append(ensure_signatures(cand.content))  # keeps Gemini's thought signatures
        ps = cand.content.parts
        return Turn(
            text="\n".join(p.text for p in ps if p.text and not p.thought),
            thoughts=[p.text for p in ps if p.thought and p.text],
            calls=[ToolCall(p.function_call.id, p.function_call.name, dict(p.function_call.args or {}))
                   for p in ps if p.function_call],
            finish=cand.finish_reason.name if cand.finish_reason else "STOP",
            model=self.llm.model,
        )


# Gemini 3 models reject a history whose tool calls have no "thought signature". Calls made by an older
# model (after a fallback) have none, so they get Google's documented placeholder signature.
PLACEHOLDER_SIGNATURE = b"skip_thought_signature_validator"


def ensure_signatures(content: types.Content) -> types.Content:
    for part in content.parts or []:
        if part.function_call and not part.thought_signature:
            part.thought_signature = PLACEHOLDER_SIGNATURE
    return content


def _parts(resp) -> list:
    try:
        return resp.candidates[0].content.parts or []
    except (AttributeError, IndexError, TypeError):
        return []


SEARCH_MODELS = os.getenv("GEMINI_SEARCH_MODELS", "gemini-3.5-flash,gemini-3.6-flash,gemini-2.5-flash")
_search_quota_used_up = False  # set after a 429, so later searches go straight to the fallback engines


def google_search(query: str) -> str:
    """Web search through Gemini's built-in Google Search grounding (included in the free tier).

    Returns a short summary of what the search found plus the source pages. Raises on failure so
    the caller can fall back to another search engine.
    """
    global _search_quota_used_up
    if _search_quota_used_up:
        raise RuntimeError("Google Search quota used up for this run")
    client = genai.Client(http_options=types.HttpOptions(api_version="v1beta", timeout=60_000))
    config = types.GenerateContentConfig(tools=[types.Tool(google_search=types.GoogleSearch())])
    prompt = (f"Search the web for: {query}\nReport the specific facts found (numbers, dates, names), "
              "briefly, as bullet points. Do not add anything the search did not show.")
    last = None
    for model in [m.strip() for m in SEARCH_MODELS.split(",") if m.strip()]:
        try:
            resp = client.models.generate_content(model=model, contents=prompt, config=config)
        except errors.APIError as e:
            last = e
            continue
        meta = resp.candidates[0].grounding_metadata if resp.candidates else None
        chunks = (meta.grounding_chunks if meta else None) or []
        if not resp.text or not chunks:
            last = ValueError("search returned no grounded results")
            continue
        sources = "\n".join(f"- {c.web.title}: {c.web.uri}" for c in chunks[:8] if c.web)
        return f"(via Google Search)\n{resp.text.strip()}\n\nSources:\n{sources}"
    if isinstance(last, errors.APIError) and last.code == 429:
        _search_quota_used_up = True
    raise last or ValueError("no search model configured")
