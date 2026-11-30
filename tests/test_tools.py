import pytest

from agent import tools


@pytest.fixture(autouse=True)
def tmp_workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "WORKSPACE", tmp_path)
    return tmp_path


def test_calculator_math():
    assert tools.calculator("(120*3 + 45) / 4") == "101.25"
    assert tools.calculator("round(sqrt(16) + pi, 2)") == "7.14"
    assert tools.calculator("sum(1, 2, 3)") == "6"


@pytest.mark.parametrize("expr", ["__import__('os').system('ls')", "open('x')", "1 +", "a.b"])
def test_calculator_rejects_unsafe_or_invalid(expr):
    with pytest.raises(ValueError):
        tools.calculator(expr)


def test_file_roundtrip():
    tools.write_file("notes/a.txt", "hello")
    assert tools.read_file("notes/a.txt") == "hello"


def test_paths_cannot_escape_workspace():
    with pytest.raises(ValueError, match="outside the workspace"):
        tools.read_file("../../etc/passwd")


def test_run_python_ok_and_error():
    assert tools.run_python("print(2 + 2)") == "4"
    with pytest.raises(ValueError, match="exited with code 1"):
        tools.run_python("raise SystemExit(1)")


def test_fetch_url_rejects_non_http():
    with pytest.raises(ValueError):
        tools.fetch_url("file:///etc/passwd")


def test_web_search_rejects_empty_query():
    with pytest.raises(ValueError):
        tools.web_search("   ")


def test_tool_definitions_cover_every_tool():
    defs = tools.tool_definitions()
    assert {d["name"] for d in defs} == set(tools.TOOLS)
    assert all(d["input_schema"]["additionalProperties"] is False for d in defs)


def test_ad_links_are_detected():
    assert tools._is_ad("https://www.bing.com/aclick?ld=abc")
    assert not tools._is_ad("https://www.castelodesaojorge.pt/en/")
