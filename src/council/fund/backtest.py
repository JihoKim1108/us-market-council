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
