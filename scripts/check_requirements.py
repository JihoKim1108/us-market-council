"""Run the REQ -> evidence mapping (config/requirements.yaml) and print a result table."""
from __future__ import annotations

import glob
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PY = str(ROOT / ".venv" / "bin" / "python") if (ROOT / ".venv" / "bin" / "python").exists() else sys.executable
REMOTE = ROOT / "reports" / "remote_verification.json"
ICON = {"pass": "✅", "fail": "❌", "pending-remote": "⏳ pending-remote", "pending-final": "⏳ pending-final"}


def run_pytest(nodes: list[str]) -> tuple[str, str]:
    r = subprocess.run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", *nodes], cwd=ROOT,
                       capture_output=True, text=True)
    last = (r.stdout.strip().splitlines() or ["no output"])[-1]
    return ("pass" if r.returncode == 0 else "fail"), f"pytest {' '.join(nodes)} -> {last}"


def check_live_run() -> tuple[str, str]:
    for meta_path in sorted((ROOT / "data" / "runs").glob("*/run_meta.json"), reverse=True):
        meta = json.loads(meta_path.read_text())
        if meta.get("backend") in ("claude_cli", "anthropic_api") and meta.get("status") in ("ok", "ok_with_warnings"):
            d = meta_path.parent
            missing = [f for f in ("anchors.json", "brief.json", "r1.json", "r2.json", "r3.json", "cio.json",
                                   "stats.json", "falsifier_check.json", "usage.json") if not (d / f).exists()]
            if not missing:
                return "pass", f"{d.relative_to(ROOT)} ({meta['backend']}, {meta['status']}, agents {len(meta['agents_ok'])})"
    return "fail", "no successful live (non-mock) run under data/runs/"


def check(c: dict) -> tuple[str, str]:
    t = c["type"]
    if t == "pytest":
        return run_pytest(c["nodes"])
    if t == "cmd":
        r = subprocess.run(c["cmd"], cwd=ROOT, shell=True, capture_output=True, text=True)
        last = ((r.stdout + r.stderr).strip().splitlines() or [""])[-1]
        return ("pass" if r.returncode == 0 else "fail"), f"`{c['cmd']}` -> {last[:120]}"
    if t == "file_contains":
        p = ROOT / c["path"]
        if not p.exists():
            return "fail", f"{c['path']} missing"
        text = p.read_text(encoding="utf-8")
        miss = [s for s in c["contains"] if s not in text]
        return ("fail", f"{c['path']} missing {miss}") if miss else ("pass", f"{c['path']} contains required text")
    if t == "final_doc":
        p = ROOT / c["path"]
        if not p.exists():
            return "pending-final", f"{c['path']} is written in the final step"
        text = p.read_text(encoding="utf-8")
        miss = [s for s in c["contains"] if s not in text]
        holes = re.findall(r"__[A-Z][A-Z_]+__", text)
        if holes:
            return "fail", f"{c['path']} has unfilled template markers {sorted(set(holes))}"
        return ("fail", f"{c['path']} missing {miss}") if miss else ("pass", f"{c['path']} complete")
    if t == "glob_json":
        files = sorted(glob.glob(str(ROOT / c["glob"])))
        for f in reversed(files):
            d = json.loads(Path(f).read_text())
            if all(d.get(k) == v for k, v in c.get("require", {}).items()) and \
                    all((d.get(k) or 0) >= v for k, v in c.get("min_field", {}).items()):
                return "pass", f"{Path(f).relative_to(ROOT)} (pass {d.get('pass_count')}/{d.get('agent_count')}, consistent rate {d.get('consistent_rate')})"
        return "fail", f"no file matching {c['glob']} with {c.get('require')}"
    if t == "live_run":
        return check_live_run()
    if t == "remote":
        if not REMOTE.exists():
            return "pending-remote", "reports/remote_verification.json not yet written (GitHub step)"
        d = json.loads(REMOTE.read_text())
        v = d.get(c["field"])
        return ("pass", f"remote {c['field']}: {d.get(c['field'] + '_evidence', v)}") if v else \
            ("fail", f"remote {c['field']} is {v!r}")
    if t == "in_verify":
        return ("pass", "executed as last step of `make verify` (all earlier steps passed)") \
            if os.environ.get("COUNCIL_IN_VERIFY") == "1" else ("pending-final", "run via `make verify`")
    return "fail", f"unknown check type {t}"


def combine(states: list[str]) -> str:
    if "fail" in states:
        return "fail"
    for s in ("pending-remote", "pending-final"):
        if s in states:
            return s
    return "pass"


def main() -> int:
    reqs = yaml.safe_load((ROOT / "config" / "requirements.yaml").read_text(encoding="utf-8"))
    rows, results = [], {}
    for rid, spec in reqs.items():
        outs = [check(c) for c in spec["checks"]]
        state = combine([s for s, _ in outs])
        results[rid] = {"title": spec["title"], "state": state, "evidence": [e for _, e in outs]}
        rows.append((rid, state, spec["title"], outs))
    print("| REQ | 상태 | 요구사항 | 증거 |\n|---|---|---|---|")
    for rid, state, title, outs in rows:
        ev = "<br>".join(f"{ICON[s][0]} {e}" for s, e in outs)
        print(f"| {rid} | {ICON[state]} | {title} | {ev} |")
    out = ROOT / "reports" / "requirements_result.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2))
    fails = [r for r, v in results.items() if v["state"] == "fail"]
    print(f"\ncheck_requirements: {len(results) - len(fails)}/{len(results)} not failing; failing: {fails or 'none'}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
