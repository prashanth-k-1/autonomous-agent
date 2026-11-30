"""Runs tool calls safely: validates input, retries transient failures, injects test failures.

Result of every call is a ToolResult. Errors are never raised to the agent loop; they are
returned to the LLM as `is_error` tool results so it can decide how to recover.
"""

import time
from dataclasses import dataclass
from typing import Callable

from .tools import TOOLS, TransientError

MAX_RETRIES = 2          # extra attempts after the first one, for transient errors only
BACKOFF_SECONDS = 1.0    # 1s, then 2s


@dataclass
class ToolResult:
    output: str
    is_error: bool
    attempts: int
    seconds: float


class FailureInjector:
    """Deliberately breaks a tool to test recovery.

    mode 'timeout': the tool raises a transient timeout `times` times in a row
                    (with the default of 3 this outlasts the executor's retries,
                    so the LLM sees the failure and must adapt).
    mode 'garbage': the first call returns a corrupted, unexpected result
                    instead of an error, to test whether the LLM notices.
    """

    def __init__(self, tool: str, mode: str = "timeout", times: int = 3):
        if tool not in TOOLS:
            raise ValueError(f"Unknown tool '{tool}'. Choose from: {', '.join(TOOLS)}")
        if mode not in ("timeout", "garbage"):
            raise ValueError("mode must be 'timeout' or 'garbage'")
        self.tool, self.mode, self.remaining = tool, mode, (times if mode == "timeout" else 1)

    @classmethod
    def parse(cls, spec: str | None) -> "FailureInjector | None":
        """Parse 'tool' or 'tool:mode' from the CLI."""
        if not spec:
            return None
        tool, _, mode = spec.partition(":")
        return cls(tool, mode or "timeout")

    def maybe_fail(self, tool: str) -> str | None:
        if tool != self.tool or self.remaining <= 0:
            return None
        self.remaining -= 1
        if self.mode == "timeout":
            raise TransientError(f"[injected] {tool} timed out after 15s")
        return "@@#!! ERR#??? <<corrupted response: 0xDEADBEEF>> ~~%%"


class Executor:
    def __init__(self, injector: FailureInjector | None = None,
                 confirm: Callable[[str, dict], bool] | None = None,
                 on_retry: Callable[[str, int, str], None] | None = None):
        self.injector = injector
        self.confirm = confirm          # asked before running code; None = always allow
        self.on_retry = on_retry or (lambda *a: None)

    def run(self, name: str, args: dict) -> ToolResult:
        start = time.monotonic()
        if name not in TOOLS:
            return ToolResult(f"Unknown tool '{name}'. Available: {', '.join(TOOLS)}", True, 0, 0.0)
        fn, _, schema = TOOLS[name]
        missing = [k for k in schema["required"] if not isinstance(args.get(k), str)]
        if missing:
            return ToolResult(f"Missing or invalid arguments: {missing}", True, 0, 0.0)
        if name == "run_python" and self.confirm and not self.confirm(name, args):
            return ToolResult("The user declined to run this code. Find another way.", True, 0, 0.0)

        attempt = 0
        while True:
            attempt += 1
            try:
                injected = self.injector.maybe_fail(name) if self.injector else None
                output = injected if injected is not None else fn(**args)
                return ToolResult(output, False, attempt, time.monotonic() - start)
            except TransientError as e:
                if attempt > MAX_RETRIES:
                    return ToolResult(f"{e} (gave up after {attempt} attempts)", True, attempt,
                                      time.monotonic() - start)
                self.on_retry(name, attempt, str(e))
                time.sleep(BACKOFF_SECONDS * attempt)
            except Exception as e:  # bad input, bad code, missing file: let the LLM fix it
                return ToolResult(f"{type(e).__name__}: {e}", True, attempt, time.monotonic() - start)
