"""Visible trace of the run: pretty console output plus a machine-readable JSONL log."""

import json
import time
from pathlib import Path

COLORS = {"plan": "36", "think": "90", "tool": "33", "result": "32", "error": "31", "retry": "35", "info": "1"}


class Tracer:
    def __init__(self, run_dir: Path, color: bool = True):
        self.run_dir = run_dir
        run_dir.mkdir(parents=True, exist_ok=True)
        self._jsonl = (run_dir / "trace.jsonl").open("a")
        self._log = (run_dir / "transcript.log").open("a")
        self.color = color
        self.events: list[dict] = []
        self.start = time.monotonic()

    def event(self, kind: str, text: str, **data) -> None:
        record = {"t": round(time.monotonic() - self.start, 2), "kind": kind, "text": text, **data}
        self.events.append(record)
        self._jsonl.write(json.dumps(record, default=str) + "\n")
        self._jsonl.flush()

        label = f"[{record['t']:>6.1f}s] {kind.upper():<7}"
        line = f"{label} {text}"
        self._log.write(line + "\n")
        self._log.flush()
        print(f"\033[{COLORS.get(kind, '0')}m{line}\033[0m" if self.color else line)

    def tool_events(self) -> list[dict]:
        return [e for e in self.events if e["kind"] in ("tool", "result", "error")]

    def close(self) -> None:
        self._jsonl.close()
        self._log.close()
