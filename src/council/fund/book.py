"""Paper accounts. Append-only ledger: a decision made on day D is filled at the first market close after D."""
from __future__ import annotations

from bisect import bisect_right
from datetime import date
from typing import Any

from council.fund.history import ASSETS, bond_return


class Prices:
    """Total-return growth of each asset between two dates, from public index and yield series."""

    def __init__(self, sp500: list[tuple[date, float]], y10: list[tuple[date, float]], tb3: list[tuple[date, float]],
                 gold: float, div_yield: float):
        self.s = {"sp": sp500, "y": y10, "t": tb3}
        self.keys = {k: [d for d, _ in v] for k, v in self.s.items()}
        self.gold, self.dy = gold, div_yield

    def at(self, k: str, d: date) -> float:
        i = bisect_right(self.keys[k], d) - 1
        if i < 0:
            raise ValueError(f"no {k} price on or before {d}")
        return self.s[k][i][1]

    @property
    def last(self) -> date:
        return min(v[-1] for v in self.keys.values())

    def first_after(self, d: date) -> date | None:
        i = bisect_right(self.keys["sp"], d)
        return self.keys["sp"][i] if i < len(self.keys["sp"]) and self.keys["sp"][i] <= self.last else None

    def growth(self, a: str, d0: date, d1: date) -> float:
        yrs = (d1 - d0).days / 365.25
        if a == "equity":
            return self.at("sp", d1) / self.at("sp", d0) * (1 + self.dy * yrs)
        if a == "bond":
            y0, y1 = self.at("y", d0), self.at("y", d1)
            return 1 + bond_return(y0, y1) - y0 / 1200 + y0 / 100 * yrs
        if a == "cash":
            return 1 + self.at("t", d0) / 100 * yrs
        return 1.0      # gold is monthly: applied once when a new month is published (see mark)


def new_ledger(ids: list[str]) -> dict[str, Any]:
    return {"accounts": {i: {"nav": [], "w": None, "target": None, "pending": None, "trades": []} for i in ids},
            "gold": None, "marked": None}


def order(ledger: dict, account: str, target: dict[str, float], decided_on: str) -> None:
    acc = ledger["accounts"][account]
    acc["target"] = {a: round(target[a], 4) for a in ASSETS}
    acc["pending"] = {"decided_on": decided_on, "w": acc["target"]}


def mark(ledger: dict, px: Prices, cost: float) -> None:
    """Bring every account up to the last common market date, filling pending orders on the way."""
    end = px.last
    gold_g = px.gold / ledger["gold"] if ledger["gold"] else 1.0
    for acc in ledger["accounts"].values():
        pend = acc["pending"]
        fill_on = px.first_after(date.fromisoformat(pend["decided_on"])) if pend else None
        if not acc["nav"]:
            if not fill_on:
                continue
            acc["nav"], acc["w"], acc["pending"] = [[fill_on.isoformat(), 100.0]], dict(pend["w"]), None
            acc["trades"].append({"date": fill_on.isoformat(), "turnover": 0.0, "w": pend["w"]})
            _roll(acc, px, fill_on, end, 1.0)
            continue
        d0 = date.fromisoformat(acc["nav"][-1][0])
        if fill_on and d0 <= fill_on <= end:
            _roll(acc, px, d0, fill_on, gold_g)
            turn = sum(abs(pend["w"][a] - acc["w"][a]) for a in ASSETS) / 2
            acc["nav"][-1][1] = round(acc["nav"][-1][1] * (1 - 2 * cost * turn), 6)
            acc["w"], acc["pending"] = dict(pend["w"]), None
            acc["trades"].append({"date": fill_on.isoformat(), "turnover": round(turn, 4), "w": pend["w"]})
            _roll(acc, px, fill_on, end, 1.0)
        else:
            _roll(acc, px, d0, end, gold_g)
    if any(a["nav"] for a in ledger["accounts"].values()) or ledger["gold"] is None:
        ledger["gold"] = px.gold
    ledger["marked"] = end.isoformat()


def _roll(acc: dict, px: Prices, d0: date, d1: date, gold_g: float) -> None:
    if d1 < d0 or (d1 == d0 and gold_g == 1.0):
        return
    g = {a: (gold_g if a == "gold" else px.growth(a, d0, d1)) for a in ASSETS}
    tot = sum(acc["w"][a] * g[a] for a in ASSETS)
    v = round(acc["nav"][-1][1] * tot, 6)
    acc["w"] = {a: acc["w"][a] * g[a] / tot for a in ASSETS}
    if d1 == d0:
        acc["nav"][-1][1] = v
    else:
        acc["nav"].append([d1.isoformat(), v])


def perf(acc: dict) -> dict | None:
    nav = acc["nav"]
    if len(nav) < 2:
        return None
    peak, mdd = nav[0][1], 0.0
    for _, v in nav:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    return {"since": nav[0][0], "until": nav[-1][0], "ret": nav[-1][1] / nav[0][1] - 1, "mdd": mdd,
            "drawdown": nav[-1][1] / peak - 1}
