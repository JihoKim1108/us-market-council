"""Command line entry: python -m council <command>."""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import date, datetime, timezone

from council.config import paths_for
from council.data.anchors import build_anchors
from council.store import RunStore


def today_utc() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def cmd_fetch(args: argparse.Namespace) -> int:
    run_date = args.date or today_utc()
    anchors, log_entries = build_anchors(date.fromisoformat(run_date))
    p = paths_for(args.backend)
    store = RunStore(p["runs_dir"], p["db_path"])
    store.save(run_date, "anchors.json", {"anchors": anchors, "fetch_log": log_entries})
    ok = sum(1 for e in log_entries if e["status"] == "ok")
    print(f"fetched {ok}/{len(log_entries)} series, {len(anchors)} anchors -> {store.run_dir(run_date)}/anchors.json")
    for a in anchors:
        print(f"  {a.anchor_id:28s} {a.display:>14s}  {a.obs_date or '-':10s} {a.freshness}")
    return 0 if ok == len(log_entries) else 1


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="council")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="command", required=True)
    f = sub.add_parser("fetch", help="collect FRED anchors")
    f.add_argument("--date")
    f.add_argument("--backend", default="data_only")
    f.set_defaults(func=cmd_fetch)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s", stream=sys.stderr)
    return int(args.func(args) or 0)
