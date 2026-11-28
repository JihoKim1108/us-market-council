"""Collect remote (GitHub) evidence into reports/remote_verification.json for REQ-01/13/16.

Usage: python scripts/record_remote.py <owner/repo> <run_id> <pages_url> <expected_date>
Uses `gh` and HTTP GET; prints only non-secret metadata.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def gh_json(args: list[str]) -> dict:
    return json.loads(subprocess.run(["gh", *args], capture_output=True, text=True, check=True).stdout)


def fetch(url: str) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": "us-market-council-verify/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        return getattr(e, "code", 0) or 0, ""


def main() -> int:
    repo, run_id, pages_url, expected_date = sys.argv[1:5]
    repo_info = gh_json(["repo", "view", repo, "--json", "url,visibility,createdAt"])
    run = gh_json(["run", "view", run_id, "--repo", repo, "--json", "status,conclusion,url,event,createdAt,jobs"])
    status, body, attempts = 0, "", 0
    for attempts in range(1, 11):
        status, body = fetch(pages_url)
        if status == 200 and expected_date in body:
            break
        time.sleep(30)
    live_meta = ROOT / "data" / "runs" / expected_date / "run_meta.json"
    subprocess.run(["git", "pull", "--quiet"], cwd=ROOT)
    meta = json.loads(live_meta.read_text()) if live_meta.exists() else {}
    out = {
        "recorded_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repo_created": bool(repo_info.get("url")),
        "repo_created_evidence": f"{repo_info.get('url')} ({repo_info.get('visibility')}, created {repo_info.get('createdAt')})",
        "actions_run_success": run.get("conclusion") == "success",
        "actions_run_success_evidence": f"{run.get('url')} conclusion={run.get('conclusion')} event={run.get('event')}",
        "actions_live_run_success": run.get("conclusion") == "success" and meta.get("backend") in ("claude_cli", "anthropic_api"),
        "actions_live_run_success_evidence": f"{run.get('url')} backend={meta.get('backend')} status={meta.get('status')}",
        "pages_http_200_with_date": status == 200 and expected_date in body,
        "pages_http_200_with_date_evidence": f"GET {pages_url} -> HTTP {status}, contains {expected_date}: {expected_date in body} (attempts {attempts})",
    }
    path = ROOT / "reports" / "remote_verification.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if all(out[k] for k in ("repo_created", "actions_run_success", "pages_http_200_with_date")) else 1


if __name__ == "__main__":
    sys.exit(main())
