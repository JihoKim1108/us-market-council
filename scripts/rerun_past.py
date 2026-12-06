"""Re-run a past weekly date in the current format without later information.

- FRED series are cut at the last observation the original run actually saw
  (per fred_id, taken from the archived anchors.json), so data published after
  that date does not leak in.
- The context brief generated on that date is reused (--reuse-brief).
- FactSet Earnings Insight: only editions dated on or before the run date are used.

Usage: python scripts/rerun_past.py 2026-11-28 data/archive/2026-11-28_pre_assets [backend]
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

from council.data.earnings import http_getter
from council.data.fred import Series, fetch_series, make_client
from council.debate import run


def main() -> int:
    run_date, archive = sys.argv[1], Path(sys.argv[2])
    backend = sys.argv[3] if len(sys.argv) > 3 else "claude_cli"
    seen: dict[str, date] = {}
    for a in json.loads((archive / "anchors.json").read_text())["anchors"]:
        if a.get("obs_date") and a.get("fred_id"):
            d = date.fromisoformat(a["obs_date"])
            seen[a["fred_id"]] = max(seen.get(a["fred_id"], d), d)
    client = make_client()
    cut_log: dict[str, str] = {}

    def capped(fid: str) -> Series:
        s = fetch_series(fid, client)
        cap = seen.get(fid, date.fromisoformat(run_date))
        s.observations = [(d, v) for d, v in s.observations if d <= cap]
        cut_log[fid] = cap.isoformat()
        return s

    try:
        # FactSet Earnings Insight: fetch_latest only takes editions dated on or before run_date
        meta = run(run_date, backend, fetcher=capped, reuse_brief=True, earnings_get=http_getter())
    finally:
        client.close()
    print(json.dumps({"cut_at": cut_log, **{k: meta[k] for k in ("run_date", "status", "exit_code", "agents_ok")}},
                     ensure_ascii=False, indent=1))
    return int(meta["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
