"""Combine the base portfolio and the members' accounts. Rules only, no AI."""
from __future__ import annotations

from datetime import date

from council.fund.book import perf
from council.fund.history import ASSETS


def months_between(a: str, b: str) -> float:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days / 30.44


def authority(ledger: dict, c: dict) -> tuple[dict, str]:
    """How much of the members' average lean is used. Record decides, after review_months."""
    au = c["authority"]
    com, base = perf(ledger["accounts"]["committee"]), perf(ledger["accounts"]["base"])
    n = months_between(com["since"], com["until"]) if com else 0.0
    if not com or not base or n < au["review_months"]:
        return au["start"], f"첫 {au['review_months']}개월은 {au['start']['share']:.0%}로 고정합니다."
    gap = com["ret"] - base["ret"]
    if gap <= 0:
        return au["stopped"], "기본 포트폴리오보다 성과가 나빠 AI 조정을 멈췄습니다."
    if gap / (n / 12) >= 0.005 and com["mdd"] >= base["mdd"] - 0.02:
        return au["grown"], "기본 포트폴리오를 앞서 위원회 의견을 더 많이 반영합니다."
    return au["start"], "성과 차이가 작아 처음 정한 반영 비율을 유지합니다."


def member_shares(ledger: dict, ids: list[str], c: dict) -> dict[str, float]:
    """Equal votes for the first year; after that ±50% at most, by excess return shrunk towards zero."""
    base = perf(ledger["accounts"]["base"])
    raw = {}
    for i in ids:
        p = perf(ledger["accounts"][i])
        n = months_between(p["since"], p["until"]) if p else 0.0
        if not p or not base or n < c["authority"]["review_months"]:
            raw[i] = 1.0
        else:
            ex = (p["ret"] - base["ret"]) / (n / 12) * (n / (n + 36))
            raw[i] = max(0.5, min(1.5, 1 + 10 * ex))
    s = sum(raw.values())
    return {i: v / s for i, v in raw.items()}


def risk(w: dict[str, float]) -> float:
    return w["equity"] + 0.5 * w["gold"]


def combine(base: dict[str, float], members: dict[str, dict[str, float]], shares: dict[str, float], auth: dict,
            drawdown: float, c: dict) -> tuple[dict[str, float], list[str]]:
    """base + share × (members' average − base). One common scale keeps the sum at 1 and every asset within the cap.

    The share (not the cap) is what normally binds: if the cap always did, the members' judgements would never show."""
    notes: list[str] = []
    lean = {a: sum(shares[i] * (members[i][a] - base[a]) for i in members) for a in ASSETS}
    top = max(abs(v) for v in lean.values()) or 1.0
    k = min(auth["share"], auth["cap"] / top)
    if drawdown <= c["limits"]["drawdown_guard"] and risk({a: base[a] + k * lean[a] for a in ASSETS}) > risk(base):
        k = 0.0
        notes.append("고점 대비 손실이 커서 위험을 늘리는 조정을 막았습니다.")
    w = {a: base[a] + k * lean[a] for a in ASSETS}
    for a in ("gold", "equity"):
        lo, hi = c["limits"][a]
        x = max(lo, min(hi, w[a]))
        if abs(x - w[a]) > 1e-9:
            notes.append("자산별 한도에 맞춰 비중을 줄이거나 늘렸습니다.")
            w["cash"] += w[a] - x
            w[a] = x
    if w["cash"] < 0:
        w["bond"] += w["cash"]
        w["cash"] = 0.0
    return w, notes


def cap_turnover(old: dict[str, float] | None, new: dict[str, float], cap: float) -> tuple[dict[str, float], float]:
    if not old:
        return new, 0.0
    turn = sum(abs(new[a] - old[a]) for a in ASSETS) / 2
    k = min(1.0, cap / turn) if turn else 1.0
    return {a: old[a] + k * (new[a] - old[a]) for a in ASSETS}, turn * k


def tidy(w: dict[str, float]) -> dict[str, float]:
    """Whole percents that sum to 100 (what a person can actually trade)."""
    p = {a: int(w[a] * 100 + 1e-9) for a in ASSETS}
    for a in sorted(ASSETS, key=lambda a: p[a] - w[a] * 100)[:100 - sum(p.values())]:
        p[a] += 1
    return {a: p[a] / 100 for a in ASSETS}
