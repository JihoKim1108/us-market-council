import json
import subprocess
from types import SimpleNamespace

import pytest

from council.llm.anthropic_api import AnthropicAPIBackend, build_request
from council.llm.base import AuthError, LLMError, SchemaError, extract_json, inline_schema
from council.llm.claude_cli import ClaudeCLIBackend, build_command, parse_response
from council.llm.mock import MockBackend
from council.schemas import FidelityAnswer, R1Output


def cli_ok(structured=None, result="", cost=0.01):
    return json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": result,
                       "structured_output": structured, "usage": {"input_tokens": 12, "output_tokens": 34,
                       "cache_read_input_tokens": 100, "cache_creation_input_tokens": 5},
                       "total_cost_usd": cost, "duration_ms": 1500, "modelUsage": {"claude-sonnet-5-5": {}}})


class FakeRunner:
    def __init__(self, outputs):
        self.outputs, self.calls = list(outputs), []

    def __call__(self, cmd, **kw):
        self.calls.append((cmd, kw))
        out = self.outputs.pop(0)
        if isinstance(out, Exception):
            raise out
        rc = 1 if '"is_error": true' in out else 0
        return subprocess.CompletedProcess(cmd, rc, stdout=out, stderr="")


def make_cli(outputs):
    b = ClaudeCLIBackend(binary="/fake/claude", runner=FakeRunner(outputs))
    b.sleep = lambda s: None
    return b


def test_cli_command_contract():
    cmd = build_command("/x/claude", "SYS", {"type": "object"}, "sonnet", None)
    assert "--bare" not in cmd
    assert cmd[:2] == ["/x/claude", "-p"]
    for flag in ("--output-format", "--model", "--system-prompt", "--no-session-persistence", "--json-schema",
                 "--disallowedTools", "--strict-mcp-config"):
        assert flag in cmd
    assert cmd[cmd.index("--tools") + 1] == ""
    web = build_command("/x/claude", "S", None, "sonnet", ["WebSearch", "WebFetch"])
    assert web[web.index("--tools") + 1] == "WebSearch,WebFetch" and "--allowedTools" in web


def test_cli_structured_output_and_usage():
    b = make_cli([cli_ok(structured={"answer_ko": "준비"})])
    parsed, usage = b.complete("s", "u", FidelityAnswer, "sonnet")
    assert parsed.answer_ko == "준비"
    assert (usage.input_tokens, usage.output_tokens, usage.cache_read_tokens, usage.cost_usd) == (12, 34, 100, 0.01)
    cmd, kw = b.runner.calls[0]
    assert kw["input"] == "u" and kw["cwd"] != "." and "council-cli-" in kw["cwd"]


def test_cli_falls_back_to_result_text_json():
    b = make_cli([cli_ok(structured=None, result='설명\n```json\n{"answer_ko": "텍스트"}\n```')])
    assert b.complete("s", "u", FidelityAnswer, "sonnet")[0].answer_ko == "텍스트"


def test_cli_auth_error_not_retried():
    err = json.dumps({"type": "result", "is_error": True, "result": "Failed to authenticate: OAuth session expired"})
    b = make_cli([err, cli_ok(structured={"answer_ko": "x"})])
    with pytest.raises(AuthError):
        b.complete("s", "u", FidelityAnswer, "sonnet")
    assert len(b.runner.calls) == 1


def test_cli_rate_limit_retried_with_backoff():
    err = json.dumps({"type": "result", "is_error": True, "result": "API Error: 529 overloaded"})
    b = make_cli([err, err, cli_ok(structured={"answer_ko": "ok"})])
    sleeps = []
    b.sleep = sleeps.append
    assert b.complete("s", "u", FidelityAnswer, "sonnet")[0].answer_ko == "ok"
    assert sleeps == [2.0, 4.0]


def test_cli_timeout_is_transient_then_exhausted():
    b = make_cli([subprocess.TimeoutExpired("c", 1)] * 3)
    with pytest.raises(LLMError):
        b.complete("s", "u", FidelityAnswer, "sonnet")


def test_cli_schema_retry_then_fail():
    bad = cli_ok(structured={"wrong": 1})
    b = make_cli([bad, bad, bad])
    with pytest.raises(SchemaError):
        b.complete("s", "u", FidelityAnswer, "sonnet")
    assert len(b.runner.calls) == 3
    assert "스키마 검증에 실패" in b.runner.calls[1][1]["input"]


def test_parse_response_non_json_auth():
    with pytest.raises(AuthError):
        parse_response("Invalid API key · Please run /login", 1, "")


def test_inline_schema_has_no_refs_and_injects_enums():
    s = inline_schema(R1Output, {"anchor_id": ["ust10y", "vix"]})
    txt = json.dumps(s)
    assert "$ref" not in txt and "$defs" not in txt
    assert s["properties"]["evidence"]["items"]["properties"]["anchor_id"]["enum"] == ["ust10y", "vix"]


def test_extract_json_variants():
    assert extract_json('pre {"a": {"b": 1}} post') == {"a": {"b": 1}}
    with pytest.raises(ValueError):
        extract_json("no json here")


# ---------------------------------------------------------------- anthropic_api contract
class FakeMessages:
    def __init__(self, msg):
        self.msg, self.requests = msg, []

    def create(self, **req):
        self.requests.append(req)
        return self.msg


def test_api_contract_forced_tool_and_parse():
    msg = SimpleNamespace(content=[SimpleNamespace(type="tool_use", name="submit", input={"answer_ko": "api"})],
                          usage=SimpleNamespace(input_tokens=7, output_tokens=9, cache_read_input_tokens=0,
                                                cache_creation_input_tokens=0))
    fm = FakeMessages(msg)
    b = AnthropicAPIBackend(client=SimpleNamespace(messages=fm))
    parsed, usage = b.complete("sys", "user", FidelityAnswer, "sonnet")
    assert parsed.answer_ko == "api" and usage.input_tokens == 7
    req = fm.requests[0]
    assert req["model"] == "claude-sonnet-5-5" and req["system"] == "sys"
    assert req["tool_choice"] == {"type": "tool", "name": "submit"}
    assert req["tools"][-1]["input_schema"]["properties"]["answer_ko"]["type"] == "string"


def test_api_web_tools_request_shape():
    req = build_request("s", "u", {"type": "object"}, "opus", ["WebSearch", "WebFetch"])
    types = [t.get("type") for t in req["tools"]]
    assert "web_search_20260318" in types and "web_fetch_20260318" in types
    assert req["model"] == "claude-opus-5-5" and req["tool_choice"] == {"type": "any"}


def test_api_missing_key_is_auth_error(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    b = AnthropicAPIBackend()
    with pytest.raises(AuthError):
        b.complete("s", "u", FidelityAnswer, "sonnet")


# ---------------------------------------------------------------- mock
def test_mock_deterministic_and_uses_real_anchors(anchors):
    from council.personas import all_cards
    meta = {"card": all_cards()["marks"], "anchors": anchors}
    a, _ = MockBackend().complete("s", "u", R1Output, "sonnet", meta={**meta, "stage": "r1", "agent": "marks"})
    b, _ = MockBackend().complete("s", "u", R1Output, "sonnet", meta={**meta, "stage": "r1", "agent": "marks"})
    assert a == b
    displays = {x.display for x in anchors}
    assert any(d in a.core_thesis_ko for d in displays)


def test_backend_switch_is_one_setting(monkeypatch):
    from council import debate
    assert debate.get_backend("data_only") is None
    assert debate.get_backend("mock").name == "mock"
    assert debate.get_backend("claude_cli").name == "claude_cli"
    assert debate.get_backend("anthropic_api").name == "anthropic_api"


def test_cli_structured_output_retries_exhausted_goes_to_schema_retry():
    exhausted = json.dumps({"type": "result", "subtype": "error_max_structured_output_retries", "is_error": True,
                            "result": "", "usage": {"input_tokens": 1, "output_tokens": 1}, "total_cost_usd": 0.0})
    b = make_cli([exhausted, cli_ok(structured={"answer_ko": "복구"})])
    parsed, usage = b.complete("s", "u", FidelityAnswer, "sonnet")
    assert parsed.answer_ko == "복구" and usage.attempts == 2
    assert "스키마 검증에 실패" in b.runner.calls[1][1]["input"]
