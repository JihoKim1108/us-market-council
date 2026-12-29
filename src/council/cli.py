"""Command line entry: python -m council <command>."""
from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import subprocess
import sys
from datetime import date, datetime, timezone

from council.config import paths_for, resolve, settings
from council.data.anchors import build_anchors
from council.store import RunStore

BACKENDS = ["claude_cli", "anthropic_api", "mock", "data_only"]


def today_utc() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _store(backend: str) -> RunStore:
    p = paths_for(backend)
    return RunStore(p["runs_dir"], p["db_path"])


def cmd_fetch(args) -> int:
    run_date = args.date or today_utc()
    from council.data.earnings import add_earnings_anchors
    anchors, log_entries = build_anchors(date.fromisoformat(run_date))
    store = _store(args.backend)
    anchors, earn_log = add_earnings_anchors(anchors, date.fromisoformat(run_date), store.db_path)
    print(f"earnings: {earn_log['status']} {earn_log.get('report_date', earn_log.get('error', ''))}")
    store.save(run_date, "anchors.json", {"anchors": anchors, "fetch_log": log_entries, "earnings_log": earn_log})
    ok = sum(1 for e in log_entries if e["status"] == "ok")
    print(f"fetched {ok}/{len(log_entries)} series, {len(anchors)} anchors -> {store.run_dir(run_date)}/anchors.json")
    for a in anchors:
        print(f"  {a.anchor_id:28s} {a.display:>14s}  {a.obs_date or '-':10s} {a.freshness}")
    return 0 if ok == len(log_entries) else 1


def cmd_earnings_backfill(args) -> int:
    from council.data.earnings import backfill
    dates = [date.fromisoformat(d.strip()) for d in args.dates.split(",") if d.strip()]
    rows = backfill(dates, _store(args.backend).db_path)
    for r in rows:
        print(json.dumps(r, ensure_ascii=False))
    return 0 if all(r["status"] == "ok" for r in rows) else 1


def cmd_brief(args) -> int:
    from council.context.brief import make_brief
    from council.debate import get_backend
    run_date = args.date or today_utc()
    backend = get_backend(args.backend)
    if backend is None:
        print("data_only backend has no LLM; brief skipped")
        return 0
    anchors, _ = build_anchors(date.fromisoformat(run_date))
    brief, usage = make_brief(backend, run_date, anchors, settings()["models"]["brief"])
    store = _store(args.backend)
    store.save(run_date, "brief.json", brief)
    print(json.dumps({k: brief[k] for k in ("status", "as_of", "error")}, ensure_ascii=False))
    for e in brief["events"]:
        print(f"- {e['date']} [{e['category']}] {e['title_ko']} <{e['source_url']}>")
    return 0 if brief["status"] == "ok" else 1


def _run_pipeline(args) -> int:
    from council.debate import run
    run_date = args.date or today_utc()
    meta = run(run_date, args.backend, brief_enabled=False if getattr(args, "no_brief", False) else None,
               reuse_brief=getattr(args, "reuse_brief", False))
    print(json.dumps({k: meta[k] for k in ("run_date", "backend", "status", "exit_code", "validation", "agents_ok")},
                     ensure_ascii=False))
    for w in meta["warnings"]:
        print(f"WARN {w}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(f"## US Market Council {run_date}\n\n- backend: `{meta['backend']}`\n- status: **{meta['status']}**\n"
                     f"- agents ok: {len(meta['agents_ok'])}/7\n- validation: `{meta['validation']}`\n")
            for w in meta["warnings"]:
                fh.write(f"- ⚠ {w}\n")
            for r in meta.get("replacements", []):
                fh.write(f"- 대체 문장 적용: {r['stage']}/{r['agent']} `{r['path']}` 토큰 `{r['token']}`\n")
    code = int(meta["exit_code"])
    if getattr(args, "strict", False):
        v = meta["validation"]
        if v["final_violations"] or meta["status"] not in ("ok", "ok_with_warnings", "data_only") or \
                (args.backend != "data_only" and len(meta["agents_ok"]) != 7):
            print("STRICT: run did not fully validate", file=sys.stderr)
            return code or 3
        print("STRICT OK: schema + numeric validation passed for all agents and CIO")
    return code


def cmd_debate(args) -> int:
    return _run_pipeline(args)


def cmd_run(args) -> int:
    code = _run_pipeline(args)
    if not args.no_site:
        site_code = cmd_site(argparse.Namespace(backend=args.backend, out=None, check=False))
        code = code or site_code
    return code


def cmd_fund(args) -> int:
    """Weekly run of the paper fund (docs/fund/DESIGN.md). Dated by the Korean calendar: Saturday, after Friday's close."""
    from council import issues
    from council.fund import engine
    folder = resolve("data/fund_mock") if args.backend == "mock" else engine.FUND_DIR
    from council.weekly import report, views
    day, mock = args.date or datetime.now(issues.KST).date().isoformat(), args.backend == "mock"
    doc = engine.run(day, args.backend, folder=folder, report=report.load(day, report.MOCK_DIR if mock else report.DIR), views=views.load(day, views.MOCK_DIR if mock else views.DIR))
    print(json.dumps({k: doc[k] for k in ("run_date", "backend", "status", "decided", "marked", "validation")}, ensure_ascii=False))
    print(json.dumps(doc["committee"].get("weights"), ensure_ascii=False))
    for w in doc["warnings"]:
        print(f"WARN {w}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(f"## 모의 운용 {doc['run_date']}\n\n- 방식 `{doc['backend']}`, 상태 **{doc['status']}**, 결정 {'함' if doc['decided'] else '없음(점검만)'}\n"
                     f"- 비중 `{doc['committee'].get('weights')}`\n- AI 호출 {len(doc['usage'])}회, 검증 `{doc['validation']}`\n" + "".join(f"- ⚠ {w}\n" for w in doc["warnings"]))
    return 0 if doc["status"] in ("ok", "ok_with_warnings") else 4


def _today_kst() -> str:
    from council import issues
    return datetime.now(issues.KST).date().isoformat()


def _summary(title: str, doc: dict) -> None:
    for w in doc["warnings"]:
        print(f"WARN {w}")
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        tok = sum((u.get("input_tokens") or 0) + (u.get("cache_read_tokens") or 0) + (u.get("cache_creation_tokens") or 0) for u in doc["usage"]), sum(u.get("output_tokens") or 0 for u in doc["usage"])
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"## {title} {doc['run_date']}\n\n- 방식 `{doc['backend']}`, 상태 **{doc['status']}**, AI 호출 {len(doc['usage'])}회(입력 {tok[0]:,}, 출력 {tok[1]:,} 토큰), 검증 `{doc['validation']}`\n"
                     + "".join(f"- ⚠ {w}\n" for w in doc["warnings"]))


def cmd_report(args) -> int:
    """주간 보고서(사실만)."""
    from council.weekly import indicators, report
    mock = args.backend == "mock"
    doc = report.run(args.date or _today_kst(), args.backend, folder=report.MOCK_DIR if mock else report.DIR, ind_path=resolve("data/indicators_mock.json") if mock else indicators.PATH)
    print(json.dumps({k: doc[k] for k in ("run_date", "backend", "status", "data_end", "validation")}, ensure_ascii=False))
    print(doc["text"]["headline_ko"])
    _summary("주간 보고서", doc)
    return 0 if doc["status"] in ("ok", "data_only") else 4


def cmd_views(args) -> int:
    """위원 7명이 그날 보고서를 읽고 남기는 해석."""
    from council.weekly import report, views
    mock = args.backend == "mock"
    doc = views.run(args.date or _today_kst(), args.backend, folder=views.MOCK_DIR if mock else views.DIR, reports=report.MOCK_DIR if mock else report.DIR)
    if doc is None:
        print("보고서가 없거나 AI를 쓰지 않는 실행이라 위원회 해석을 만들지 않았습니다.")
        return 0
    print(json.dumps({"run_date": doc["run_date"], "status": doc["status"], "members": {k: v["tone"] for k, v in doc["members"].items()}, "validation": doc["validation"]}, ensure_ascii=False))
    _summary("위원회 해석", doc)
    return 0 if doc["status"] == "ok" else 4


def cmd_site(args) -> int:
    from council.site.build import build_site, check_site
    backend = args.backend or "auto"
    if backend == "auto":
        backend = "claude_cli"
    store = _store(backend)
    out = resolve(args.out or settings()["paths"]["site_dir"])
    if backend == "mock":
        out = resolve(args.out or "site_dist_mock")
    from council.fund.engine import FUND_DIR, list_decisions
    fund_dir = resolve("data/fund_mock") if backend == "mock" else FUND_DIR
    from council.weekly import indicators, report, views
    from council.weekly import page as week_page
    week = week_page.load(report.MOCK_DIR, views.MOCK_DIR, resolve("data/indicators_mock.json")) if backend == "mock" else week_page.load(report.DIR, views.DIR, indicators.PATH)
    pages = build_site(store, out, fund_dir if list_decisions(fund_dir) else None, week)
    print(f"site built: {out} ({len(pages)} pages)")
    if getattr(args, "check", False):
        problems = check_site(out)
        for p in problems:
            print(f"SITE CHECK FAIL: {p}")
        if problems:
            return 4
        print("SITE CHECK OK: all required sections present and non-empty")
    return 0


def cmd_fidelity(args) -> int:
    from council.debate import get_backend
    from council.fidelity import run_all
    backend = get_backend(args.backend)
    if backend is None:
        print("data_only backend cannot run fidelity tests")
        return 1
    rep = run_all(backend, args.backend, agents=args.agents.split(",") if args.agents else None,
                  attempt_label=args.label)
    for a, p in rep["agents"].items():
        print(f"{a:12s} pass={p['pass']} {p['counts']}")
    print(f"pass {rep['pass_count']}/{rep['agent_count']}, consistent rate {rep['consistent_rate']} -> {rep['path']}")
    return 0 if rep["pass_count"] == rep["agent_count"] else 1


def cmd_doctor(args) -> int:
    from council.llm.claude_cli import auth_source, find_claude
    ok = True
    print(f"python: {sys.version.split()[0]} ({sys.executable})")
    if sys.version_info < (3, 11):
        print("  FAIL python >= 3.11 required"); ok = False
    binary = find_claude()
    print(f"claude cli: {binary or 'NOT FOUND'}")
    if binary:
        v = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=30)
        print(f"  version: {v.stdout.strip()}")
    print(f"auth source for claude_cli: {auth_source()} (value not shown)")
    print(f"CLAUDE_CODE_OAUTH_TOKEN set: {bool(os.environ.get('CLAUDE_CODE_OAUTH_TOKEN'))}")
    print(f"ANTHROPIC_API_KEY set: {bool(os.environ.get('ANTHROPIC_API_KEY'))}")
    print(f"FRED_API_KEY set: {bool(os.environ.get('FRED_API_KEY'))}")
    for tool in ("git", "node"):
        print(f"{tool}: {shutil.which(tool) or 'NOT FOUND'}")
    from council.data.fred import fetch_series
    try:
        s = fetch_series("DGS10")
        print(f"FRED reachable: DGS10 latest {s.valid()[-1][0]} via {s.via}")
    except Exception as e:  # noqa: BLE001
        print(f"FRED FAIL: {e}"); ok = False
    # FactSet Earnings Insight (earnings anchors): a failure only degrades those anchors to "missing",
    # so it is reported as a warning and does not fail the doctor.
    from datetime import date as _date

    from council.data.earnings import fetch_latest, http_getter
    try:
        snap = fetch_latest(_date.today(), http_getter())
        line = f"FactSet Earnings Insight reachable: edition {snap.report_date}"
    except Exception as e:  # noqa: BLE001
        line = f"FactSet Earnings Insight WARN: {e.__class__.__name__}: {str(e)[:200]}"
    print(line)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write(f"- {line}\n")
    backend = args.backend
    if backend == "claude_cli" and not binary:
        print("FAIL: claude_cli backend selected but CLI not found"); ok = False
    if backend == "claude_cli" and args.ping:
        from council.llm.claude_cli import ClaudeCLIBackend
        from council.schemas import FidelityAnswer
        try:
            _, u = ClaudeCLIBackend().complete("Reply in Korean.", "한 단어로 답하라: 준비", FidelityAnswer, "sonnet",
                                                meta={"stage": "doctor"})
            print(f"claude_cli ping OK ({u.duration_ms} ms)")
        except Exception as e:  # noqa: BLE001
            print(f"claude_cli ping FAIL: {e.__class__.__name__}: {str(e)[:200]}"); ok = False
    if backend == "anthropic_api" and not os.environ.get("ANTHROPIC_API_KEY"):
        print("FAIL: anthropic_api backend selected but ANTHROPIC_API_KEY missing"); ok = False
    print("doctor:", "OK" if ok else "PROBLEMS FOUND")
    return 0 if ok else 1


def cmd_overdue(args) -> int:
    """Exit 3 and print an issue text when the scheduled Saturday passed without a new run (D-031)."""
    from council import issues
    from council.fund.engine import list_decisions
    from council.weekly.report import list_reports
    o = issues.overdue(_store("claude_cli").list_runs() + list_decisions() + list_reports(), datetime.now(timezone.utc))
    if not o:
        print("새 회차가 예정대로 있습니다.")
        return 0
    m, d = int(o["slot"][5:7]), int(o["slot"][8:])
    print(f"발행 지연: {m}/{d} 회차\n")
    print(f"예정 시각 {o['due']}에서 {o['late_hours']}시간이 지났지만 새 회차가 없습니다(마지막 회차 {o['last'] or '없음'}).\n")
    print("- Actions의 weekly-council 실행 기록에서 실패한 단계를 확인해 주세요.")
    print("- 고친 뒤 weekly-council을 직접 실행하면 됩니다.")
    print(f"- 그 주에 발행하지 못하면 원인을 config/missed_issues.yaml에 {o['slot']}로 적어 주세요. 아카이브에 표시됩니다.")
    return 3


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="council", description="US Market Council")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="command", required=True)

    f = sub.add_parser("fetch", help="collect FRED anchors")
    f.add_argument("--date"); f.add_argument("--backend", default="data_only", choices=BACKENDS)
    f.set_defaults(func=cmd_fetch)

    eb = sub.add_parser("earnings-backfill", help="store past FactSet Earnings Insight editions")
    eb.add_argument("--dates", required=True, help="comma-separated publication dates, e.g. 2026-11-06,2026-11-13")
    eb.add_argument("--backend", default=settings()["backend"], choices=BACKENDS)
    eb.set_defaults(func=cmd_earnings_backfill)

    b = sub.add_parser("brief", help="context brief only")
    b.add_argument("--date"); b.add_argument("--backend", default=settings()["backend"], choices=BACKENDS)
    b.set_defaults(func=cmd_brief)

    for name, fn, hlp in (("debate", cmd_debate, "full debate without site"), ("run", cmd_run, "full pipeline + site")):
        r = sub.add_parser(name, help=hlp)
        r.add_argument("--backend", default=settings()["backend"], choices=BACKENDS)
        r.add_argument("--date")
        r.add_argument("--no-brief", action="store_true")
        r.add_argument("--reuse-brief", action="store_true",
                       help="reuse brief.json already saved for --date (past-date re-run without later news)")
        r.add_argument("--strict", action="store_true", help="non-zero exit unless every output validated")
        if name == "run":
            r.add_argument("--no-site", action="store_true")
        r.set_defaults(func=fn)

    r = sub.add_parser("fund", help="weekly run of the paper fund")
    r.add_argument("--backend", default=settings()["backend"], choices=BACKENDS)
    r.add_argument("--date")
    r.set_defaults(func=cmd_fund)

    for name, fn, hlp in (("report", cmd_report, "weekly fact report"), ("views", cmd_views, "the committee reads the report")):
        w = sub.add_parser(name, help=hlp)
        w.add_argument("--backend", default=settings()["backend"], choices=BACKENDS)
        w.add_argument("--date")
        w.set_defaults(func=fn)

    s = sub.add_parser("site", help="build static site")
    s.add_argument("--backend", default="auto", choices=BACKENDS + ["auto"])
    s.add_argument("--out"); s.add_argument("--check", action="store_true")
    s.set_defaults(func=cmd_site)

    fi = sub.add_parser("fidelity", help="persona fidelity test")
    fi.add_argument("--backend", default=settings()["backend"], choices=BACKENDS)
    fi.add_argument("--agents"); fi.add_argument("--label", default="initial")
    fi.set_defaults(func=cmd_fidelity)

    o = sub.add_parser("overdue", help="exit 3 when the scheduled issue is missing")
    o.set_defaults(func=cmd_overdue)

    d = sub.add_parser("doctor", help="environment / auth check")
    d.add_argument("--backend", default=settings()["backend"], choices=BACKENDS)
    d.add_argument("--ping", action="store_true", help="make one tiny LLM call")
    d.set_defaults(func=cmd_doctor)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s", stream=sys.stderr)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    return int(args.func(args) or 0)
