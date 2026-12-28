"""Backtest of the code-only base rule against simple benchmarks. AI judgement is never backtested here."""
from __future__ import annotations

import math
from typing import Callable

from council.fund.history import ASSETS, Month

BASE = {"equity": 0.60, "bond": 0.25, "gold": 0.15}
COST = 0.001


def trend_weights(levels: dict[str, list[float]], base: dict[str, float] = BASE, months: int = 10,
                  cut: float = 0.5) -> dict[str, float]:
    """Each risky slice loses `cut` of itself to cash while its total-return index is under its average."""
    w = {}
    for a, x in base.items():
        s = levels[a]
        below = len(s) >= months and s[-1] < sum(s[-months:]) / months
        w[a] = x * (1 - cut) if below else x
    w["cash"] = 1 - sum(w.values())
    return w


def fixed(w: dict[str, float]) -> Callable:
    full = {a: w.get(a, 0.0) for a in ASSETS}
    return lambda levels: full


def simulate(ms: list[Month], rule: Callable, start: str, cost: float = COST) -> list[tuple[str, float]]:
    """Signal from month t, traded at the average price of t+1, earning from t+2 on."""
    levels = {a: [1.0] for a in ASSETS}
    queue: list[dict[str, float]] = []
    held: dict[str, float] | None = None
    out = []
    for m in ms:
        if held is not None and m.ym >= start:
            g = sum(held[a] * (1 + m.r(a)) for a in ASSETS)
            drift = {a: held[a] * (1 + m.r(a)) / g for a in ASSETS}
            target = queue[-1] if queue else held       # decided on last month's data, traded this month
            turn = sum(abs(target[a] - drift[a]) for a in ASSETS) / 2
            out.append((m.ym, g * (1 - 2 * cost * turn) - 1))
            held = target
        elif queue:
            held = queue[-1]
        for a in ASSETS:
            levels[a].append(levels[a][-1] * (1 + m.r(a)))
        queue.append(rule(levels))
    return out


def stats(rs: list[tuple[str, float]], cash: dict[str, float]) -> dict[str, float]:
    x = [r for _, r in rs]
    n = len(x)
    lvl, peak, mdd = 1.0, 1.0, 0.0
    for r in x:
        lvl *= 1 + r
        peak = max(peak, lvl)
        mdd = min(mdd, lvl / peak - 1)
    ex = [r - cash[ym] for ym, r in rs]
    mean = sum(ex) / n
    sd = math.sqrt(sum((e - mean) ** 2 for e in ex) / (n - 1))
    return {"cagr": lvl ** (12 / n) - 1, "vol": sd * math.sqrt(12), "sharpe": mean / sd * math.sqrt(12), "mdd": mdd,
            "worst_12m": min(math.prod(1 + r for r in x[i:i + 12]) - 1 for i in range(max(1, n - 11))), "months": n}


PERIODS = {"전체": ("1975-01", "9999"), "1975–1999": ("1975-01", "1999-12"), "2000–2012": ("2000-01", "2012-12"),
           "2013–최근": ("2013-01", "9999")}
SIXTY_FORTY = {"equity": 0.6, "bond": 0.4}


def cut_period(rs, span):
    return [(ym, r) for ym, r in rs if span[0] <= ym <= span[1]]


def run_all(ms: list[Month]) -> dict:
    """Preregistered test (docs/fund/PREREGISTRATION.md): main rule, benchmarks, neighbours, verdict."""
    start = PERIODS["전체"][0]
    cash = {m.ym: m.cash for m in ms}
    static = {**BASE}
    series = {"base": simulate(ms, trend_weights, start), "static": simulate(ms, fixed(static), start),
              "sixty_forty": simulate(ms, fixed(SIXTY_FORTY), start),
              "sp500": simulate(ms, fixed({"equity": 1.0}), start, cost=0.0)}
    table = {k: {p: stats(cut_period(rs, span), cash) for p, span in PERIODS.items()} for k, rs in series.items()}
    ref = table["sixty_forty"]
    better = lambda t: t["sharpe"] > ref["전체"]["sharpe"] and t["mdd"] >= 0.8 * ref["전체"]["mdd"]  # noqa: E731
    neighbours = []
    for n in (8, 9, 10, 11, 12):
        for c in (0.5, 1.0):
            for g in (0.10, 0.15, 0.20):
                if (n, c, g) == (10, 0.5, 0.15):
                    continue
                b = {"equity": 0.60, "bond": 0.40 - g, "gold": g}
                t = stats(simulate(ms, lambda lv, b=b, n=n, c=c: trend_weights(lv, b, n, c), start), cash)
                neighbours.append({"months": n, "cut": c, "gold": g, **t, "ok": better(t)})
    b = table["base"]
    subs = [p for p in PERIODS if p != "전체"]
    checks = {
        "sharpe": b["전체"]["sharpe"] > ref["전체"]["sharpe"] and sum(b[p]["sharpe"] > ref[p]["sharpe"] for p in subs) >= 2,
        "mdd": b["전체"]["mdd"] >= 0.8 * ref["전체"]["mdd"],
        "cagr": b["전체"]["cagr"] >= ref["전체"]["cagr"] - 0.005,
        "robust": sum(x["ok"] for x in neighbours) >= 0.8 * len(neighbours),
        "trend_earns_place": b["전체"]["mdd"] >= 0.9 * table["static"]["전체"]["mdd"]
        and b["전체"]["sharpe"] >= table["static"]["전체"]["sharpe"]}
    return {"last_month": ms[-1].ym, "table": table, "neighbours": neighbours, "checks": checks,
            "passed": all(checks[k] for k in ("sharpe", "mdd", "cagr", "robust")), "series": series}
