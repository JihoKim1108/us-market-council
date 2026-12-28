"""Monthly total-return history (Shiller S&P 500, FRED yields, gold) used by the base rule and the backtest."""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from council.config import ROOT

HIST_DIR = ROOT / "data" / "history"
SOURCES = {
    "sp500": "https://raw.githubusercontent.com/datasets/s-and-p-500/main/data/data.csv",
    "gold": "https://raw.githubusercontent.com/datasets/gold-prices/main/data/monthly.csv",
    "gs10": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=GS10",
    "tb3": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=TB3MS",
    "cpi": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPIAUCSL",
}
ASSETS = ("equity", "bond", "gold", "cash")


@dataclass
class Month:
    ym: str
    equity: float   # total return of the month
    bond: float
    gold: float
    cash: float

    def r(self, a: str) -> float:
        return getattr(self, a)


def _rows(name: str, folder: Path) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO((folder / f"{name}.csv").read_text(encoding="utf-8"))))


def _fred(name: str, folder: Path) -> dict[str, float]:
    out = {}
    for r in _rows(name, folder):
        d, v = list(r.values())[:2]
        if v not in ("", "."):
            out[d[:7]] = float(v)
    return out


def bond_return(y0: float, y1: float, years: float = 10.0) -> float:
    """One month of a par bond bought at yield y0 (%) and repriced at y1 (%), semi-annual coupons."""
    c, y, n = y0 / 200, y1 / 200, years * 2 - 1 / 6
    price = c * (1 - (1 + y) ** -n) / y + (1 + y) ** -n if y > 0 else 1 + c * n
    return price - 1 + y0 / 1200


def shiller(folder: Path = HIST_DIR) -> dict[str, dict[str, float | None]]:
    out: dict[str, dict[str, float | None]] = {}
    div = earn = None
    for r in _rows("sp500", folder):
        f = lambda k: float(r[k]) if r.get(k) not in (None, "", "0", "0.0") else None  # noqa: E731
        div, earn = f("Dividend") or div, f("Earnings") or earn   # recent months lag: carry the last known value
        out[r["Date"][:7]] = {"price": f("SP500"), "div": div, "earn": earn, "cape": f("PE10")}
    return out


def load(folder: Path = HIST_DIR) -> list[Month]:
    sp, gs, tb = shiller(folder), _fred("gs10", folder), _fred("tb3", folder)
    gold = {r["Date"][:7]: float(r["Price"]) for r in _rows("gold", folder)}
    yms = sorted(set(sp) & set(gs) & set(tb) & set(gold))
    out = []
    for p, c in zip(yms, yms[1:]):
        out.append(Month(c, (sp[c]["price"] + sp[c]["div"] / 12) / sp[p]["price"] - 1, bond_return(gs[p], gs[c]),
                         gold[c] / gold[p] - 1, tb[p] / 1200))
    return out


def refresh(folder: Path = HIST_DIR, get=None) -> dict[str, str]:
    """Download the five files. A failed download keeps the previous copy (status says so)."""
    import httpx
    folder.mkdir(parents=True, exist_ok=True)
    get = get or (lambda u: httpx.get(u, timeout=60, follow_redirects=True).raise_for_status().text)
    status = {}
    for name, url in SOURCES.items():
        try:
            text = get(url)
            if len(text.splitlines()) < 500:
                raise ValueError("too few rows")
            (folder / f"{name}.csv").write_text(text, encoding="utf-8")
            status[name] = "ok"
        except Exception as e:  # noqa: BLE001 - any failure keeps the stored copy
            status[name] = f"kept: {type(e).__name__}"
    status["checked_on"] = date.today().isoformat()
    return status
