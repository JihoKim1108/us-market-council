"""Track record: score past asset-class views against what FRED later showed (code only).

A view on (asset, horizon) made on run date D is scored once the proxy series has an
observation at or after D + score_weeks. The realised outcome is mapped to 확대/중립/축소
with a fixed neutral band (config/assets.yaml); a view is a hit when it equals that.
Abstentions (기권) and CIO "판단 보류" are not scored. Baselines use the same rule.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from council.config import assets
from council.data.fred import Series
from council.store import RunStore

BASELINES = {"always_neutral": "항상 중립", "always_overweight": "항상 확대", "trend": "직전 추세 추종"}


def _on_or_before(s: Series, d: date) -> tuple[date, float] | None:
    c = [(od, v) for od, v in s.valid() if od <= d]
    return c[-1] if c else None


def outcome(spec: dict, series: dict[str, Series], start: date, end: date) -> dict | None:
    """Change of the proxy from `start` to `end` in the asset's own sign convention
    (positive = good for holding the asset). None when data is missing."""
    sc = spec["score"]
    s = series.get(sc["series"])
    if s is None:
        return None
    a, b = _on_or_before(s, start), _on_or_before(s, end)
    if not a or not b or b[0] <= a[0]:
        return None
    m = sc["measure"]
    if m == "pct_change":
        val = (b[1] / a[1] - 1) * 100
    elif m == "yield_change_inverted":
        val = -(b[1] - a[1]) * 100
    elif m == "carry_minus_equity":
        eq = series.get(sc["vs_series"])
        ea, eb = (_on_or_before(eq, start), _on_or_before(eq, end)) if eq else (None, None)
        if not ea or not eb:
            return None
        carry = a[1] * (b[0] - a[0]).days / 365
        val = carry - (eb[1] / ea[1] - 1) * 100
    else:
        raise ValueError(f"unknown measure {m}")
    return {"start_date": a[0].isoformat(), "end_date": b[0].isoformat(), "start_value": a[1], "end_value": b[1],
            "value": round(val, 4), "unit": sc["unit"]}


def realised_view(value: float, band: float) -> str:
    return "확대" if value > band else "축소" if value < -band else "중립"


def _collect(store: RunStore, before: str) -> list[dict]:
    items = []
    for d in store.list_runs():
        if d >= before:
            continue
        r3 = (store.load(d, "r3.json") or {}).get("outputs") or {}
        for agent, out in r3.items():
            for v in out.get("asset_views", []) or []:
                if v["view"] in ("확대", "중립", "축소"):
                    items.append({"run_date": d, "owner": agent, "asset": v["asset"], "horizon": v["horizon"],
                                  "view": v["view"]})
        cio = ((store.load(d, "cio.json") or {}).get("output") or {})
        for c in cio.get("asset_calls", []) or []:
            if c["view"] in ("확대", "중립", "축소"):
                items.append({"run_date": d, "owner": "cio", "asset": c["asset"], "horizon": c["horizon"],
                              "view": c["view"]})
    return items


def _rate(rows: list[dict], key: str = "hit") -> dict:
    n = len(rows)
    hits = sum(1 for r in rows if r[key])
    return {"n": n, "hits": hits, "rate": round(hits / n, 3) if n else None}


def score_all(store: RunStore, run_date: str, series: dict[str, Series]) -> dict[str, Any]:
    cfg = assets()
    specs = {a["id"]: a for a in cfg["assets"]}
    scored, pending = [], []
    as_of = date.fromisoformat(run_date)
    for it in _collect(store, run_date):
        spec = specs.get(it["asset"])
        if not spec:
            continue
        weeks = int(cfg["horizons"][it["horizon"]]["score_weeks"])
        start = date.fromisoformat(it["run_date"])
        due = start + timedelta(weeks=weeks)
        if due > as_of:                       # never look past the scoring date (no look-ahead on backfills)
            pending.append({**it, "due_date": due.isoformat()})
            continue
        oc = outcome(spec, series, start, due)
        if oc is None or date.fromisoformat(oc["end_date"]) < due - timedelta(days=4):
            pending.append({**it, "due_date": due.isoformat()})
            continue
        band = float(spec["score"]["bands"][it["horizon"]])
        real = realised_view(oc["value"], band)
        prior = outcome(spec, series, start - timedelta(weeks=weeks), start)
        trend = realised_view(prior["value"], band) if prior else None
        scored.append({**it, **oc, "band": band, "realised": real, "hit": it["view"] == real,
                       "base_always_neutral": real == "중립", "base_always_overweight": real == "확대",
                       "base_trend": (trend == real) if trend else False})
    by_owner: dict[str, dict] = {}
    for owner in sorted({r["owner"] for r in scored}):
        by_owner[owner] = {h: _rate([r for r in scored if r["owner"] == owner and r["horizon"] == h])
                           for h in ("short", "mid")}
    # baselines are evaluated on the committee (CIO) calls' slots so the comparison is like for like
    cio_rows = [r for r in scored if r["owner"] == "cio"]
    baselines = {name: {h: _rate([r for r in cio_rows if r["horizon"] == h], f"base_{name}")
                        for h in ("short", "mid")} for name in BASELINES}
    next_due = {h: min((p["due_date"] for p in pending if p["horizon"] == h), default=None) for h in ("short", "mid")}
    n_cio = len(cio_rows)
    return {"as_of": run_date, "scored": scored, "pending_count": len(pending), "next_due": next_due,
            "by_owner": by_owner, "baselines": baselines, "baseline_labels": BASELINES,
            "sample_note": "참고용(표본 부족)" if n_cio < 26 else None}


# ------------------------------------------------------------------ before vs after the debate (D-034)
JUDGED = ("확대", "중립", "축소")


def round_pairs(runs: list[dict], scorecard: dict | None, as_of: str) -> dict[str, Any]:
    """Pair each agent's blind R1 view with its final R3 view and reuse the stored scoring.

    The realised outcome depends only on (run_date, asset, horizon), so the R1 view is judged against
    the outcome already stored for the same agent's R3 view; nothing is fetched or re-scored.
    Only slots judged in both rounds are paired, so both rates share one denominator."""
    cfg = assets()
    weeks = {h: int(v["score_weeks"]) for h, v in cfg["horizons"].items()}
    real = {(r["run_date"], r["owner"], r["asset"], r["horizon"]): r["realised"]
            for r in (scorecard or {}).get("scored", [])}
    pairs, run_dates, one_sided = [], [], 0
    for run in sorted(runs, key=lambda r: r["run_date"]):
        d = run["run_date"]
        if d > as_of:
            continue
        r1, r3 = (((run.get(k) or {}).get("outputs") or {}) for k in ("r1", "r3"))
        found = False
        for agent, out in r3.items():
            before = {(v["asset"], v["horizon"]): v["view"] for v in (r1.get(agent) or {}).get("asset_views") or []}
            for v in out.get("asset_views") or []:
                slot = (v["asset"], v["horizon"])
                b, a = before.get(slot), v["view"]
                if b not in JUDGED or a not in JUDGED:
                    one_sided += (b in JUDGED) != (a in JUDGED)
                    continue
                found = True
                got = real.get((d, agent, *slot))
                pairs.append({"run_date": d, "agent": agent, "asset": slot[0], "horizon": slot[1],
                              "r1": b, "r3": a, "changed": a != b, "realised": got,
                              "due_date": (date.fromisoformat(d) + timedelta(weeks=weeks[slot[1]])).isoformat(),
                              "r1_hit": None if got is None else b == got, "r3_hit": None if got is None else a == got})
        if found:
            run_dates.append(d)
    return {"pairs": pairs, "runs": len(run_dates), "one_sided": one_sided}


def round_summary(pairs: list[dict]) -> dict[str, int]:
    """Counts only. Unchanged views hit or miss alike, so r3_hits - r1_hits == improved - worsened."""
    done = [p for p in pairs if p["realised"] is not None]
    ch = [p for p in done if p["changed"]]
    return {"n": len(pairs), "changed": sum(p["changed"] for p in pairs), "scored": len(done),
            "r1_hits": sum(p["r1_hit"] for p in done), "r3_hits": sum(p["r3_hit"] for p in done),
            "changed_scored": len(ch), "improved": sum(p["r3_hit"] for p in ch), "worsened": sum(p["r1_hit"] for p in ch),
            "both_missed": sum(not p["r1_hit"] and not p["r3_hit"] for p in ch)}
