"""Secret leak scan over the working tree, git history and built sites (REQ-14).

Looks for Anthropic key/token prefixes and the literal values of secret env vars
(and the local keychain token, compared in memory). Prints only locations, never values.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREFIX_PATTERNS = [re.compile("sk-" + r"ant-[A-Za-z0-9_\-]{8,}"), re.compile("oat" + r"01[A-Za-z0-9_\-]{8,}"),
                   re.compile(r"ghp_[A-Za-z0-9]{20,}"), re.compile(r"github_pat_[A-Za-z0-9_]{20,}")]
ENV_VARS = ["CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "FRED_API_KEY", "GH_TOKEN", "GITHUB_TOKEN"]
SKIP_DIRS = {".git", ".venv", "__pycache__", ".pytest_cache", "node_modules"}
BINARY_SUFFIXES = {".png", ".jpg", ".sqlite", ".pyc", ".gz", ".zip"}


def secret_values() -> list[str]:
    vals = [os.environ[v] for v in ENV_VARS if len(os.environ.get(v, "")) >= 12]
    if sys.platform == "darwin" and os.environ.get("LEAK_SCAN_KEYCHAIN", "1") == "1":
        try:
            r = subprocess.run(["security", "find-generic-password", "-s", "us-market-council-claude-oauth", "-w"],
                               capture_output=True, text=True, timeout=10)
            if len(r.stdout.strip()) >= 12:
                vals.append(r.stdout.strip())
        except (OSError, subprocess.TimeoutExpired):
            pass
    return vals


def scan_text(label: str, text: str, secrets: list[str]) -> list[str]:
    hits = []
    for rx in PREFIX_PATTERNS:
        for m in rx.finditer(text):
            hits.append(f"{label}:{text.count(chr(10), 0, m.start()) + 1}: token-like pattern")
    for s in secrets:
        idx = text.find(s)
        if idx != -1:
            hits.append(f"{label}:{text.count(chr(10), 0, idx) + 1}: secret value")
    return hits


def tree_files() -> list[Path]:
    out = []
    for p in ROOT.rglob("*"):
        if p.is_file() and not (set(p.relative_to(ROOT).parts) & SKIP_DIRS) and p.suffix not in BINARY_SUFFIXES:
            out.append(p)
    return out


def main() -> int:
    secrets = secret_values()
    hits: list[str] = []
    for p in tree_files():
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        hits += scan_text(str(p.relative_to(ROOT)), text, secrets)
    if (ROOT / ".git").exists():
        log = subprocess.run(["git", "log", "-p", "--all", "--no-color"], cwd=ROOT, capture_output=True, text=True,
                             errors="ignore").stdout
        hits += scan_text("git-history", log, secrets)
    for h in hits:
        print(h)
    print(f"leak_scan: {'FAIL' if hits else 'OK'} — scanned {len(tree_files())} files + git history, "
          f"{len(secrets)} secret value(s) compared in memory")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
