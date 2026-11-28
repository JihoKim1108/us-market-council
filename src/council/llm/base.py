"""Common LLM backend interface (REQ-10).

complete(system, user, schema, model, tools) -> (parsed, usage)
"""
from __future__ import annotations

import copy
import json
import logging
import re
import time
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError

from council.config import settings

log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    """Non-retryable LLM failure."""


class AuthError(LLMError):
    """Authentication failed: abort immediately, never retry."""


class TransientError(RuntimeError):
    """rate_limit / overloaded / timeout: retry with backoff."""


class SchemaError(RuntimeError):
    """Output did not match the schema after all attempts."""


@dataclass
class Usage:
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0
    cost_usd: float | None = 0.0
    duration_ms: int = 0
    attempts: int = 0

    def add(self, other: "Usage") -> None:
        self.model = other.model or self.model
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cache_read_tokens += other.cache_read_tokens
        self.cache_creation_tokens += other.cache_creation_tokens
        if self.cost_usd is None or other.cost_usd is None:
            self.cost_usd = None
        else:
            self.cost_usd += other.cost_usd
        self.duration_ms += other.duration_ms
        self.attempts += other.attempts or 1

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RawResult:
    data: dict[str, Any] | None      # structured output if the backend produced one
    text: str                        # free text (fallback JSON extraction)
    usage: Usage = field(default_factory=Usage)


AUTH_PATTERNS = re.compile(r"authenticat|oauth|401|invalid api key|invalid x-api-key|not logged in|/login", re.I)
TRANSIENT_PATTERNS = re.compile(r"rate.?limit|overloaded|529|503|502|timeout|timed out|temporarily|try again|"
                                r"usage limit|capacity", re.I)


def classify_error(message: str) -> type[Exception]:
    if AUTH_PATTERNS.search(message or ""):
        return AuthError
    if TRANSIENT_PATTERNS.search(message or ""):
        return TransientError
    return LLMError


def _balanced_objects(text: str):
    start = text.find("{")
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            elif ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    yield text[start:i + 1]
                    break
        start = text.find("{", start + 1)


def extract_json(text: str) -> dict[str, Any]:
    """Pull the first parseable JSON object out of free text (fenced or bare)."""
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    candidates = ([m.group(1)] if m else [])
    for c in candidates + list(_balanced_objects(text)):
        try:
            obj = json.loads(c)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            return obj
    raise ValueError("no JSON object found in model output")


def inline_schema(model: type[BaseModel], enums: dict[str, list[str]] | None = None) -> dict[str, Any]:
    """JSON schema with $refs inlined; optional enum injection by property name
    (e.g. anchor_id -> valid anchor ids) so the model sees the allowed values."""
    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                name = node["$ref"].split("/")[-1]
                return walk(copy.deepcopy(defs[name]))
            out = {k: walk(v) for k, v in node.items() if k != "title"}
            if out.get("type") == "object" and "properties" in out:
                out.setdefault("additionalProperties", False)
                if enums:
                    for prop, spec in out["properties"].items():
                        if prop in enums:
                            if spec.get("type") == "string":
                                spec["enum"] = enums[prop]
                            elif spec.get("type") == "array" and spec.get("items", {}).get("type") == "string":
                                spec["items"]["enum"] = enums[prop]
            return out
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(raw)


class Backend(ABC):
    name = "base"

    def __init__(self) -> None:
        r = settings()["retries"]
        self.max_attempts = int(r["llm_max_attempts"])
        self.backoff = float(r["backoff_base_seconds"])
        self.schema_attempts = int(r["schema_max_attempts"])
        self.sleep = time.sleep

    @abstractmethod
    def raw_call(self, system: str, user: str, json_schema: dict[str, Any], model: str,
                 tools: list[str] | None, meta: dict[str, Any]) -> RawResult:
        """One backend call. Raise AuthError / TransientError / LLMError."""

    def _call_with_retry(self, system: str, user: str, json_schema: dict, model: str,
                         tools: list[str] | None, meta: dict) -> RawResult:
        last: Exception | None = None
        for i in range(self.max_attempts):
            try:
                return self.raw_call(system, user, json_schema, model, tools, meta)
            except AuthError:
                raise
            except TransientError as e:
                last = e
                log.warning("transient LLM error (%s/%s): %s", i + 1, self.max_attempts, e)
                if i < self.max_attempts - 1:
                    self.sleep(self.backoff * (2**i))
        raise LLMError(f"transient errors exhausted: {last}")

    def complete(self, system: str, user: str, schema: type[BaseModel], model: str,
                 tools: list[str] | None = None, meta: dict[str, Any] | None = None,
                 enums: dict[str, list[str]] | None = None) -> tuple[BaseModel, Usage]:
        meta = dict(meta or {})
        json_schema = inline_schema(schema, enums)
        total = Usage(model=model)
        prompt = user
        last_err = ""
        for attempt in range(self.schema_attempts):
            meta["schema_attempt"] = attempt
            res = self._call_with_retry(system, prompt, json_schema, model, tools, meta)
            total.add(res.usage)
            try:
                data = res.data if res.data is not None else extract_json(res.text)
                parsed = schema.model_validate(data)
                total.attempts = attempt + 1
                return parsed, total
            except (ValueError, ValidationError) as e:
                last_err = str(e)[:1500]
                log.warning("schema violation (%s/%s) for %s: %s", attempt + 1, self.schema_attempts,
                            schema.__name__, last_err[:200])
                prompt = (user + "\n\n[이전 응답이 스키마 검증에 실패했다. 오류를 고쳐 스키마에 맞는 JSON 객체 하나만 출력하라]\n"
                          + last_err)
        raise SchemaError(f"{schema.__name__}: schema violation after {self.schema_attempts} attempts: {last_err[:300]}")
