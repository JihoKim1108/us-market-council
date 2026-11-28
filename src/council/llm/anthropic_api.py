"""anthropic_api backend: official Python SDK with ANTHROPIC_API_KEY.

Structured output via one forced tool (`submit`) whose input_schema is the output schema.
"""
from __future__ import annotations

import os
import time
from typing import Any

from council.config import settings
from council.llm.base import AuthError, Backend, LLMError, RawResult, TransientError, Usage

WEB_TOOLS = {
    "WebSearch": {"type": "web_search_20260318", "name": "web_search", "max_uses": 8},
    "WebFetch": {"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": 8},
}


def model_id(alias: str) -> str:
    return settings().get("anthropic_model_ids", {}).get(alias, alias)


def estimate_cost(model: str, usage: Usage) -> float | None:
    """Uses settings.pricing_usd_per_mtok if configured; otherwise None (unknown)."""
    table = settings().get("pricing_usd_per_mtok") or {}
    p = table.get(model)
    if not p:
        return None
    return (usage.input_tokens * p["input"] + usage.output_tokens * p["output"]
            + usage.cache_read_tokens * p.get("cache_read", p["input"])
            + usage.cache_creation_tokens * p.get("cache_write", p["input"])) / 1_000_000


def build_request(system: str, user: str, json_schema: dict, model: str, tools: list[str] | None) -> dict:
    tool_defs: list[dict[str, Any]] = [WEB_TOOLS[t] for t in (tools or []) if t in WEB_TOOLS]
    tool_defs.append({"name": "submit", "description": "Submit the final answer as structured JSON.",
                      "input_schema": json_schema})
    req: dict[str, Any] = {
        "model": model_id(model),
        "max_tokens": 16000,
        "system": system,
        "messages": [{"role": "user", "content": user}],
        "tools": tool_defs,
    }
    # With server web tools the model must be free to search first; otherwise force submit.
    req["tool_choice"] = {"type": "any"} if tools else {"type": "tool", "name": "submit"}
    return req


def parse_message(msg: Any, model: str, duration_ms: int) -> RawResult:
    data = None
    texts: list[str] = []
    for block in getattr(msg, "content", []) or []:
        btype = getattr(block, "type", None)
        if btype == "tool_use" and getattr(block, "name", "") == "submit":
            data = dict(block.input)
        elif btype == "text":
            texts.append(block.text)
    u = getattr(msg, "usage", None)
    usage = Usage(
        model=model_id(model),
        input_tokens=int(getattr(u, "input_tokens", 0) or 0),
        output_tokens=int(getattr(u, "output_tokens", 0) or 0),
        cache_read_tokens=int(getattr(u, "cache_read_input_tokens", 0) or 0),
        cache_creation_tokens=int(getattr(u, "cache_creation_input_tokens", 0) or 0),
        duration_ms=duration_ms,
        attempts=1,
    )
    usage.cost_usd = estimate_cost(model, usage)
    return RawResult(data=data, text="\n".join(texts), usage=usage)


class AnthropicAPIBackend(Backend):
    name = "anthropic_api"

    def __init__(self, client: Any | None = None) -> None:
        super().__init__()
        self._client = client

    @property
    def client(self):
        if self._client is None:
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise AuthError("ANTHROPIC_API_KEY is not set")
            import anthropic
            self._client = anthropic.Anthropic()
        return self._client

    def raw_call(self, system: str, user: str, json_schema: dict[str, Any], model: str,
                 tools: list[str] | None, meta: dict[str, Any]) -> RawResult:
        import anthropic
        req = build_request(system, user, json_schema, model, tools)
        t0 = time.monotonic()
        try:
            msg = self.client.messages.create(**req)
        except anthropic.AuthenticationError as e:
            raise AuthError(f"anthropic authentication failed: {e.__class__.__name__}") from e
        except anthropic.PermissionDeniedError as e:
            raise AuthError(f"anthropic permission denied: {e.__class__.__name__}") from e
        except (anthropic.RateLimitError, anthropic.InternalServerError, anthropic.APITimeoutError,
                anthropic.APIConnectionError) as e:
            raise TransientError(f"anthropic transient error: {e.__class__.__name__}") from e
        except anthropic.APIStatusError as e:
            if getattr(e, "status_code", 0) in (429, 500, 502, 503, 529):
                raise TransientError(f"anthropic status {e.status_code}") from e
            raise LLMError(f"anthropic API error: {e.__class__.__name__} {getattr(e, 'status_code', '')}") from e
        return parse_message(msg, model, int((time.monotonic() - t0) * 1000))
