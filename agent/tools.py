"""Local tools the agent can call. Each tool is a plain function plus a JSON schema.

Tools raise exceptions on failure. The executor decides whether to retry (transient errors)
or hand the error back to the LLM so it can self-correct.
"""

import ast
import math
import operator
import re
import subprocess
import sys
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

WORKSPACE = Path("workspace").resolve()
MAX_OUTPUT = 8000


class TransientError(Exception):
    """A failure worth retrying (network hiccup, timeout)."""


# ---------- calculator ----------

_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
    ast.USub: operator.neg, ast.UAdd: operator.pos,
}
_FUNCS = {name: getattr(math, name) for name in ("sqrt", "log", "log10", "exp", "sin", "cos", "tan", "ceil", "floor")}
_FUNCS.update(abs=abs, round=round, min=min, max=max, sum=lambda *a: sum(a))
_CONSTS = {"pi": math.pi, "e": math.e}


def calculator(expression: str) -> str:
    """Safely evaluate an arithmetic expression (no eval())."""

    def ev(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
            return _FUNCS[node.func.id](*[ev(a) for a in node.args])
        if isinstance(node, ast.Name) and node.id in _CONSTS:
            return _CONSTS[node.id]
        raise ValueError(f"Unsupported expression element: {ast.dump(node)[:60]}")

    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as e:
        raise ValueError(f"Invalid expression: {e.msg}") from None
    result = ev(tree.body)
    return str(round(result, 10) if isinstance(result, float) else result)


# ---------- web_search ----------

SEARCH_BACKENDS = ["bing", "duckduckgo", "brave", "mojeek", "yahoo"]  # free, keyless; tried in order
AD_URL_MARKERS = ("bing.com/aclick", "duckduckgo.com/y.js", "/aclk?", "doubleclick.net", "r.search.yahoo.com/cbclk")


def _is_ad(url: str) -> bool:
    return any(m in url for m in AD_URL_MARKERS)



def web_search(query: str) -> str:
    """Search the web. First Google Search via Gemini grounding (free tier); if that is unavailable,
    free keyless engines via the ddgs package. Free engines often throttle automated queries,
    so each one is tried in turn.
    """
    from ddgs import DDGS

    from .llm import google_search

    if not query.strip():
        raise ValueError("Search query is empty")
    try:
        return google_search(query)
    except Exception:
        pass  # fall back to keyless engines below
    network_errors = []
    for backend in SEARCH_BACKENDS:
        try:
            results = DDGS(timeout=10).text(query, max_results=6, backend=backend)
        except Exception as e:
            if "no results" not in str(e).lower():
                network_errors.append(f"{backend}: {e}")
            continue
        results = [r for r in results or [] if not _is_ad(r.get("href", ""))]
        if results:
            return f"(via {backend})\n\n" + "\n\n".join(
                f"{i}. {r['title']}\n   {r['href']}\n   {r['body']}" for i, r in enumerate(results, 1))
    if len(network_errors) == len(SEARCH_BACKENDS):  # every engine unreachable: worth retrying
        raise TransientError(f"All search engines failed: {network_errors[0]}")
    raise ValueError(f"No results for '{query}' on any search engine. Use a shorter, simpler query "
                     "(3-6 words, no quotes), or fetch_url a known site directly.")


# ---------- fetch_url ----------

class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self._skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.parts.append(data.strip())


def fetch_url(url: str) -> str:
    """Download a web page and return its readable text."""
    if not re.match(r"^https?://", url):
        raise ValueError("URL must start with http:// or https://")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (agentic-demo)"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read(2_000_000).decode(resp.headers.get_content_charset() or "utf-8", "replace")
            ctype = resp.headers.get_content_type()
    except urllib.error.HTTPError as e:
        if e.code >= 500 or e.code == 429:
            raise TransientError(f"HTTP {e.code} from {url}") from None
        raise ValueError(f"HTTP {e.code} from {url}") from None
    except (TimeoutError, urllib.error.URLError) as e:
        raise TransientError(f"Could not reach {url}: {e}") from None

    if "html" in ctype:
        parser = _TextExtractor()
        parser.feed(body)
        body = "\n".join(parser.parts)
    if not body.strip():
        raise ValueError(f"Page at {url} returned no readable text")
    return body[:MAX_OUTPUT]


# ---------- files and code ----------

def _safe_path(path: str) -> Path:
    p = (WORKSPACE / path).resolve()
    if not p.is_relative_to(WORKSPACE):
        raise ValueError(f"Path '{path}' is outside the workspace")
    return p


def read_file(path: str) -> str:
    return _safe_path(path).read_text()[:MAX_OUTPUT]


def write_file(path: str, content: str) -> str:
    p = _safe_path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    return f"Wrote {len(content)} characters to {path}"


def run_python(code: str) -> str:
    """Run a Python snippet in the workspace folder and return its output."""
    WORKSPACE.mkdir(exist_ok=True)
    script = WORKSPACE / "_snippet.py"
    script.write_text(code)
    try:
        r = subprocess.run([sys.executable, script.name], cwd=WORKSPACE, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        raise ValueError("Code ran longer than 60s and was stopped. Make it faster or smaller.") from None
    out = (r.stdout + r.stderr).strip() or "(no output)"
    if r.returncode != 0:
        raise ValueError(f"Python exited with code {r.returncode}:\n{out[-MAX_OUTPUT:]}")
    return out[-MAX_OUTPUT:]


# ---------- registry ----------

def _schema(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOLS = {
    "web_search": (web_search, "Search the web. Returns titles, URLs and snippets of the top results. "
                   "Use fetch_url afterwards to read a page in full.",
                   _schema({"query": {"type": "string"}}, ["query"])),
    "calculator": (calculator, "Evaluate an arithmetic expression exactly, e.g. '(120*3 + 45) / 4'. "
                   "Supports + - * / // % **, sqrt, log, round, min, max, sum, pi, e.",
                   _schema({"expression": {"type": "string"}}, ["expression"])),
    "fetch_url": (fetch_url, "Fetch a web page (http/https) and return its readable text, truncated to 8000 chars.",
                  _schema({"url": {"type": "string"}}, ["url"])),
    "run_python": (run_python, "Run a self-contained Python 3 script in the workspace folder and return stdout/stderr. "
                   "Use for data generation, analysis, or checking work. Standard library only.",
                   _schema({"code": {"type": "string"}}, ["code"])),
    "read_file": (read_file, "Read a text file from the workspace folder.",
                  _schema({"path": {"type": "string"}}, ["path"])),
    "write_file": (write_file, "Create or overwrite a text file in the workspace folder.",
                   _schema({"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"])),
}


def tool_definitions() -> list[dict]:
    return [{"name": n, "description": d, "input_schema": s} for n, (_, d, s) in TOOLS.items()]
