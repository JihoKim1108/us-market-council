"""Seven decision procedures. Code computes every weight; the AI may only turn one bounded dial per member (−1…+1).

The procedures translate each investor's published method into rules (sources: personas/*.yaml `procedure`).
The translation into weights is ours, not theirs.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from council.config import load_yaml, ROOT
from council.fund.history import ASSETS, Month


def cfg() -> dict:
    return load_yaml(ROOT / "config" / "fund.yaml")


@dataclass
class Inputs:
    """Everything a procedure may read: monthly history plus the latest anchor values."""
    months: list[Month]
    sp: dict[str, dict]                  # Shiller rows by YYYY-MM
    cpi: dict[str, float]
    spread: list[float]                  # BAA10Y history, newest last
    vix: list[float]
    a: dict[str, float]                  # anchor_id -> value


@dataclass
class Plan:
    weights: dict[str, float]
    steps: list[dict] = field(default_factory=list)     # {label, value, unit} shown on the page and given to the AI

    def add(self, label: str, value: float, unit: str = "", d: int = 1) -> None:
        self.steps.append({"label": label, "value": round(value, d), "unit": unit})


def clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def pctile(xs: list[float], x: float) -> float:
    return 100 * sum(v <= x for v in xs) / len(xs)


def fill(equity: float, bond: float, gold: float) -> dict[str, float]:
    """bond/gold/cash share what equity leaves; the arguments bond and gold are shares of that remainder."""
    rest = 1 - equity
    return {"equity": equity, "bond": rest * bond, "gold": rest * gold, "cash": rest * (1 - bond - gold)}


def _vol(x: Inputs, asset: str, n: int = 36) -> float:
    r = [m.r(asset) for m in x.months[-n:]]
    mu = sum(r) / len(r)
    return math.sqrt(sum((v - mu) ** 2 for v in r) / (len(r) - 1)) * math.sqrt(12)


def dalio(x: Inputs, j: float) -> Plan:
    p = Plan({})
    inv = {}
    for a, lab in (("equity", "주식"), ("bond", "국채"), ("gold", "금")):
        v = _vol(x, a)
        inv[a] = 1 / v
        p.add(f"{lab} 최근 3년 변동성", v * 100, "%")
    s = sum(inv.values())
    w = {a: 0.95 * v / s for a, v in inv.items()}
    over = max(0.0, w["gold"] - 0.20)
    w["gold"] -= over
    w["bond"] += over
    stress = x.a["ust10y_chg_4w_bp"] > 25 and x.a["usd_broad_chg_4w_pct"] < 0
    shift = 0.10 * j + (0.05 if stress else 0.0)
    shift = clamp(shift, -w["gold"], w["bond"])
    w["bond"] -= shift
    w["gold"] += shift
    p.add("국채에서 금으로 옮긴 몫", shift * 100, "%p")
    w["cash"] = 1 - sum(w.values())
    p.weights = w
    return p


def grantham(x: Inputs, j: float) -> Plan:
    p = Plan({})
    capes = {ym: r["cape"] for ym, r in x.sp.items() if r["cape"]}
    now = capes[max(capes)]
    long_, recent = (sum(v) / len(v) for v in (list(capes.values()), [c for ym, c in capes.items() if ym >= "1995"]))
    fair = (long_ + recent) / 2 * (1 + 0.15 * j)
    last = x.sp[max(ym for ym, r in x.sp.items() if r["div"])]
    dy = last["div"] / last["price"] * 100
    eq = dy + 2.0 + ((fair / now) ** (1 / 7) - 1) * 100
    bond, cash = x.a["real10y"], x.a["dtb3"] - x.a["breakeven10y"]
    p.add("지금 CAPE(10년 평균 이익 대비 주가)", now, "배")
    p.add("7년 뒤 돌아갈 적정 CAPE", fair, "배")
    p.add("주식 7년 예상 실질수익률", eq, "%")
    p.add("국채 예상 실질수익률", bond, "%")
    p.add("현금 예상 실질수익률", cash, "%")
    e = clamp(0.45 + 0.05 * (eq - bond), 0.20, 0.80)
    p.weights = fill(e, 0.60 if bond > cash else 0.25, 0.15)
    return p


def marks(x: Inputs, j: float) -> Plan:
    p = Plan({})
    capes = [r["cape"] for r in x.sp.values() if r["cape"]]
    tight = 100 - pctile(x.spread, x.spread[-1])
    calm = 100 - pctile(x.vix, x.vix[-1])
    rich = pctile(capes, capes[-1])
    temp = clamp((tight + calm + rich) / 3 + 15 * j, 0, 100)
    p.add("회사채 가산금리가 낮은 정도", tight, "점", 0)
    p.add("시장이 조용한 정도(VIX)", calm, "점", 0)
    p.add("주가가 비싼 정도(CAPE)", rich, "점", 0)
    p.add("시장 온도(높을수록 과열)", temp, "점", 0)
    p.weights = fill(clamp(0.60 - 0.007 * (temp - 50), 0.25, 0.90), 0.65, 0.05)
    return p


def implied_growth(pe: float, real_yield: float, erp: float = 4.5, payout: float = 0.75) -> float:
    """Real EPS growth for ten years that today's forward P/E needs (then 2% forever)."""
    r = (real_yield + erp) / 100

    def value(g: float) -> float:
        v, e = 0.0, 1.0
        for t in range(1, 11):
            v += e * payout / (1 + r) ** t
            e *= 1 + g
        return v + e * payout / (r - 0.02) / (1 + r) ** 10
    lo, hi = -0.10, 0.30
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if value(mid) < pe else (lo, mid)
    return (lo + hi) / 2 * 100


def mauboussin(x: Inputs, j: float) -> Plan:
    p = Plan({})
    real = {ym: r["earn"] / x.cpi[ym] for ym, r in x.sp.items() if r["earn"] and ym in x.cpi}
    yms = sorted(real)
    base = [((real[b] / real[a]) ** 0.1 - 1) * 100 for a, b in zip(yms, yms[120:])]
    g = implied_growth(x.a["fwd_pe"], x.a["real10y"])
    pct = clamp(pctile(base, g) - 15 * j, 0, 100)
    p.add("주가에 담긴 10년 실질 이익 성장률", g, "%")
    p.add("과거 10년 성장률의 중간값", sorted(base)[len(base) // 2], "%")
    p.add("기대가 과거 사례보다 높은 정도", pct, "점", 0)
    p.weights = fill(clamp(0.60 - 0.006 * (pct - 50), 0.30, 0.90), 0.60, 0.10)
    return p


SCEN = {"연착륙": {"equity": 0.75, "bond": 0.15, "gold": 0.05, "cash": 0.05},
        "끈적한 물가·고금리": {"equity": 0.35, "bond": 0.10, "gold": 0.15, "cash": 0.40},
        "침체·금융 불안": {"equity": 0.25, "bond": 0.40, "gold": 0.05, "cash": 0.30}}


def elerian(x: Inputs, j: float) -> Plan:
    p = Plan({})
    sticky = 0.25 + (0.10 if x.a["core_pce_yoy"] > 3 else 0) + (0.05 if x.a["ust10y_chg_4w_bp"] > 25 else 0)
    slump = 0.25 + (0.10 if x.a["unrate_chg"] > 0.1 else 0) + (0.05 if x.a["curve_10y2y"] < 0 else 0)
    soft = clamp(1 - sticky - slump - 0.20 * j, 0.05, 0.90)
    k = (1 - soft) / (sticky + slump)
    probs = dict(zip(SCEN, (soft, sticky * k, slump * k)))
    for n, v in probs.items():
        p.add(f"{n} 확률", v * 100, "%", 0)
    p.weights = {a: sum(probs[n] * SCEN[n][a] for n in SCEN) for a in ASSETS}
    return p


def sonders(x: Inputs, j: float) -> Plan:
    p = Plan({})
    a = x.a
    votes = [("고용이 늘었다", a["payrolls_chg"] > 0), ("실업수당 청구가 25만 건보다 적다", a["claims_4wk"] < 250000),
             ("근원 물가가 한 달 0.25% 이하로 올랐다", a["core_cpi_mom"] <= 0.25),
             ("이익 전망이 올라가고 있다", a["fwd_eps_chg_4w_pct"] > 0),
             ("장단기 금리차(10년-3개월)가 0.6%p보다 크다", a["ust10y"] - a["dtb3"] > 0.6)]
    good = sum(ok for _, ok in votes)
    net = 2 * good - len(votes) + (1 if j >= 0.5 else -1 if j <= -0.5 else 0)
    for lab, ok in votes:
        p.steps.append({"label": lab, "value": "예" if ok else "아니오", "unit": ""})
    p.add("좋은 표에서 나쁜 표를 뺀 값", net, "표", 0)
    e = 0.60 + (0.07 if net >= 3 else -0.07 if net <= -3 else 0.0)
    p.weights = {"equity": e, "bond": 0.85 - e, "gold": 0.05, "cash": 0.10}
    return p


def yardeni(x: Inputs, j: float) -> Plan:
    p = Plan({})
    a = x.a
    bull_p = 0.70 + 0.15 * j
    bull = a["fwd_eps"] * 1.08 * a["fwd_pe_10y_avg"]
    bear = a["fwd_eps"] * 0.85 * 15
    last = x.sp[max(ym for ym, r in x.sp.items() if r["div"])]
    dy = last["div"] / last["price"] * 100
    er = (bull_p * bull + (1 - bull_p) * bear) / a["sp500"] * 100 - 100 + dy
    p.add("강세 확률", bull_p * 100, "%", 0)
    p.add("강세일 때 1년 뒤 S&P 500", bull, "", 0)
    p.add("약세일 때 1년 뒤 S&P 500", bear, "", 0)
    p.add("1년 예상 수익률", er, "%")
    p.weights = fill(clamp(0.60 + 0.025 * (er - a["dtb3"]), 0.40, 0.90), 0.60, 0.10)
    return p


PROCEDURES = {"yardeni": yardeni, "sonders": sonders, "mauboussin": mauboussin, "elerian": elerian, "marks": marks,
              "dalio": dalio, "grantham": grantham}


def plan(agent: str, x: Inputs, dial: float = 0.0) -> Plan:
    p = PROCEDURES[agent](x, clamp(float(dial), -1, 1))
    assert abs(sum(p.weights.values()) - 1) < 1e-9 and min(p.weights.values()) >= -1e-9, (agent, p.weights)
    return p
