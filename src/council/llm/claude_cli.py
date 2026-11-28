"""claude_cli backend: subprocess `claude -p` using the Claude subscription (default).

Never uses --bare (bare mode ignores subscription OAuth). Each call runs in a fresh
empty temp directory so project CLAUDE.md/settings cannot leak in.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from council.config import settings
from council.llm.base import AuthError, Backend, LLMError, RawResult, TransientError, Usage, classify_error

log = logging.getLogger(__name__)

TOKEN_ENV = "CLAUDE_CODE_OAUTH_TOKEN"


def find_claude() -> str | None:
    cfg = settings()
    cands = [cfg.get("claude_cli_path")] + list(cfg.get("claude_cli_fallback_paths", []))
    found = shutil.which("claude")
    if found:
        cands.insert(0, found)
    for c in cands:
        if c and Path(os.path.expanduser(c)).is_file():
            return str(Path(os.path.expanduser(c)))
    return None


def keychain_token() -> str | None:
    """Read the subscription token from the macOS keychain (value never logged)."""
    if sys.platform != "darwin" or not shutil.which("security"):
        return None
    try:
        r = subprocess.run(["security", "find-generic-password", "-s", settings()["keychain_service"], "-w"],
                           capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    tok = r.stdout.strip()
    return tok or None


def auth_source() -> str:
    if os.environ.get(TOKEN_ENV):
        return "env"
    if settings().get("inject_keychain_token") and keychain_token():
        return "keychain"
    return "cli_login"


def build_command(binary: str, system: str, json_schema: dict | None, model: str,
                  tools: list[str] | None) -> list[str]:
    cmd = [binary, "-p", "--output-format", "json", "--model", model,
           "--system-prompt", system, "--no-session-persistence",
           "--strict-mcp-config", "--setting-sources", "",
           "--disallowedTools", "mcp__*"]
    if tools:
        cmd += ["--tools", ",".join(tools), "--allowedTools", *tools]
    else:
        cmd += ["--tools", ""]
    if json_schema is not None:
        cmd += ["--json-schema", json.dumps(json_schema, ensure_ascii=False)]
    return cmd


def parse_response(stdout: str, returncode: int, stderr: str) -> RawResult:
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        msg = (stderr or stdout or f"exit {returncode}")[-800:]
        raise classify_error(msg)(f"claude CLI returned non-JSON output (rc={returncode}): {msg}") from None
    if isinstance(data, list):  # stream-like array: take the final result element
        data = next((d for d in reversed(data) if isinstance(d, dict) and d.get("type") == "result"), {})
    result_text = str(data.get("result") or "")
    subtype = str(data.get("subtype") or "")
    if "structured_output" in subtype:
        # The CLI gave up on its own structured-output retries: hand the text to our
        # schema-retry loop (JSON extraction + pydantic + feedback) instead of failing.
        return RawResult(data=None, text=result_text, usage=_usage(data))
    if data.get("is_error") or returncode != 0:
        msg = result_text or data.get("subtype") or stderr[-500:] or f"exit {returncode}"
        raise classify_error(f"{msg} {data.get('subtype', '')}")(f"claude CLI error: {msg}")
    structured = data.get("structured_output")
    return RawResult(data=structured if isinstance(structured, dict) else None, text=result_text, usage=_usage(data))


def _usage(data: dict) -> Usage:
    u = data.get("usage") or {}
    model_usage = data.get("modelUsage") or {}
    return Usage(
        model=",".join(model_usage.keys()),
        input_tokens=int(u.get("input_tokens") or 0),
        output_tokens=int(u.get("output_tokens") or 0),
        cache_read_tokens=int(u.get("cache_read_input_tokens") or 0),
        cache_creation_tokens=int(u.get("cache_creation_input_tokens") or 0),
        cost_usd=float(data.get("total_cost_usd") or 0.0),
        duration_ms=int(data.get("duration_ms") or 0),
        attempts=1,
    )


class ClaudeCLIBackend(Backend):
    name = "claude_cli"

    def __init__(self, binary: str | None = None, runner=subprocess.run) -> None:
        super().__init__()
        self.binary = binary or find_claude()
        self.runner = runner
        self.timeout = int(settings().get("call_timeout_seconds", 600))
        self._token: str | None = None

    def _env(self) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")}
        if not env.get(TOKEN_ENV) and settings().get("inject_keychain_token"):
            if self._token is None:
                self._token = keychain_token() or ""
            if self._token:
                env[TOKEN_ENV] = self._token
        return env

    def raw_call(self, system: str, user: str, json_schema: dict[str, Any], model: str,
                 tools: list[str] | None, meta: dict[str, Any]) -> RawResult:
        if not self.binary:
            raise LLMError("claude CLI not found (set claude_cli_path in config/settings.yaml)")
        cmd = build_command(self.binary, system, json_schema, model, tools)
        workdir = tempfile.mkdtemp(prefix="council-cli-")
        t0 = time.monotonic()
        try:
            proc = self.runner(cmd, input=user, capture_output=True, text=True, cwd=workdir,
                               env=self._env(), timeout=self.timeout)
        except subprocess.TimeoutExpired as e:
            raise TransientError(f"claude CLI timeout after {self.timeout}s") from e
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
        res = parse_response(proc.stdout or "", proc.returncode, proc.stderr or "")
        if not res.usage.duration_ms:
            res.usage.duration_ms = int((time.monotonic() - t0) * 1000)
        return res


__all__ = ["ClaudeCLIBackend", "AuthError", "find_claude", "auth_source", "build_command", "parse_response"]
