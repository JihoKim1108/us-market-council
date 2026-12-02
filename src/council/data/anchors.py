"""Anchor table: the only source of numbers in the system (REQ-02, REQ-03).

Raw FRED values and mechanically derived values (changes, YoY, averages) are
computed here by code. LLMs never compute numbers.
"""
from __future__ import annotations

import calendar
import logging
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from council.config import indicators, settings
from council.data.fred import FredError, Series, fetch_series, make_client
from council.schemas import Anchor

log = logging.getLogger(__name__)


# ---------------------------------------------------------------- formatting
def fmt(value: float | None, unit: str, decimals: int, signed: bool = False) -> str:
    if value is None:
        return "산출 불가"
    sign = "+" if signed else ""
    if unit in ("index", "pt"):
        return f"{value:{sign},.{decimals}f}"
    if unit == "건":
        return f"{value:{sign},.{decimals}f}건"
    if unit == "천 명":
        return f"{value:{sign},.{decimals}f}천 명"
    if unit == "달러/배럴":
        return f"${value:{sign},.{decimals}f}"
    if unit == "bp":
        return f"{value:{sign}.{decimals}f}bp"
    return f"{value:{sign}.{decimals}f}{unit}"


# ---------------------------------------------------------------- freshness
def period_end(d: date, frequency: str) -> date:
    if frequency == "monthly":
        return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])
    if frequency == "quarterly":
        end_month = ((d.month - 1) // 3) * 3 + 3
        return date(d.year, end_month, calendar.monthrange(d.year, end_month)[1])
    return d


def business_days_between(start: date, end: date) -> int:
    if end <= start:
        return 0
    n, cur = 0, start
    while cur < end:
        cur += timedelta(days=1)
        if cur.weekday() < 5:
            n += 1
    return n


def freshness(obs: date | None, frequency: str, asof: date) -> str:
    if obs is None:
        return "unavailable"
    f = settings()["freshness"]
    end = period_end(obs, frequency)
    if frequency == "daily":
        return "fresh" if business_days_between(end, asof) <= int(f["daily_business_days"]) else "stale"
    limit = {"weekly": f["weekly_days"], "monthly": f["monthly_days"], "quarterly": f["quarterly_days"]}[frequency]
    return "fresh" if (asof - end).days <= int(limit) else "stale"


# ---------------------------------------------------------------- derivations
def latest(series: Series, asof: date | None = None) -> tuple[date, float] | None:
    vals = [(d, v) for d, v in series.valid() if asof is None or d <= asof]
    return vals[-1] if vals else None


def value_on_or_before(series: Series, d: date) -> tuple[date, float] | None:
    cand = [(od, v) for od, v in series.valid() if od <= d]
    return cand[-1] if cand else None


def shift_month(d: date, months: int) -> date:
    m = d.month - 1 + months
    return date(d.year + m // 12, m % 12 + 1, 1)


def pct_change(new: float, old: float) -> float:
    return (new / old - 1.0) * 100.0


def monthly_change(series: Series, months_back: int, asof: date) -> tuple[date, float | None, str]:
    """% change vs exactly `months_back` months earlier. If the base month is
    missing (e.g. the 2025-10 CPI gap) the result is None ("산출 불가")."""
    lt = latest(series, asof)
    if lt is None:
        return (None, None, "관측값 없음")  # type: ignore[return-value]
    d, v = lt
    base_d = shift_month(d, -months_back)
    base_v = series.value_on(base_d)
    if base_v is None:
        return d, None, f"기준월 {base_d:%Y-%m} 결측으로 산출 불가"
    return d, pct_change(v, base_v), f"{base_d:%Y-%m} 대비"


def daily_change(series: Series, days: int, asof: date, mode: str) -> tuple[date | None, float | None, str]:
    lt = latest(series, asof)
    if lt is None:
        return None, None, "관측값 없음"
    d, v = lt
    base = value_on_or_before(series, d - timedelta(days=days))
    if base is None:
        return d, None, "기준일 관측값 없음"
    bd, bv = base
    if mode == "bp":
        return d, (v - bv) * 100.0, f"{bd:%Y-%m-%d} 대비"
    if mode == "diff":
        return d, v - bv, f"{bd:%Y-%m-%d} 대비"
    return d, pct_change(v, bv), f"{bd:%Y-%m-%d} 대비"


def last_change_date(series: Series, asof: date) -> date | None:
    vals = [(d, v) for d, v in series.valid() if d <= asof]
    for i in range(len(vals) - 1, 0, -1):
        if vals[i][1] != vals[i - 1][1]:
            return vals[i][0]
    return None


# ---------------------------------------------------------------- builder
def _anchor(spec: dict, anchor_id: str, label: str, value: float | None, unit: str, decimals: int,
            obs: date | None, series: Series | None, asof: date, derived: bool, note: str = "",
            signed: bool = False, fresh_obs: date | None = None) -> Anchor:
    fetched = series.fetched_at_utc if series else None
    fresh = "unavailable" if value is None else freshness(fresh_obs or obs, spec["frequency"], asof)
    return Anchor(
        anchor_id=anchor_id,
        series_key=spec["key"],
        fred_id=spec["fred_id"],
        label_ko=label,
        value=None if value is None else round(value, 6),
        unit=unit,
        decimals=decimals,
        display=fmt(value, unit, decimals, signed=signed),
        obs_date=obs.isoformat() if obs else None,
        fetched_at_utc=fetched,
        source_url=f"https://fred.stlouisfed.org/series/{spec['fred_id']}",
        frequency=spec["frequency"],
        freshness=fresh,
        derived=derived,
        note_ko=note,
    )


def anchors_for_series(spec: dict, series: Series | None, asof: date) -> list[Anchor]:
    key, unit, dec, lab = spec["key"], spec["unit"], int(spec["decimals"]), spec["label_ko"]
    out: list[Anchor] = []
    A = lambda *a, **k: out.append(_anchor(spec, *a, series=series, asof=asof, **k))  # noqa: E731

    if series is None:
        lt = None
    else:
        lt = latest(series, asof)

    if key == "gdp_real_saar":
        vals = [(d, v) for d, v in (series.valid() if series else []) if d <= asof]
        cur = vals[-1] if vals else None
        prev = vals[-2] if len(vals) > 1 else None
        A(key, lab, cur[1] if cur else None, "%", dec, cur[0] if cur else None, derived=False,
          note=f"{_quarter(cur[0])} 기준" if cur else "")
        A(f"{key}_prev", f"{lab} — 직전 분기", prev[1] if prev else None, "%", dec, prev[0] if prev else None,
          derived=False, note=f"{_quarter(prev[0])} 기준" if prev else "", fresh_obs=cur[0] if cur else None)
        return out

    if key in ("cpi", "core_cpi", "core_pce"):
        if key != "core_pce":
            d, v, n = monthly_change(series, 1, asof) if series else (None, None, "수집 실패")
            A(f"{key}_mom", f"{lab} 전월비", v, "%", 1, d, derived=True, note=n, signed=True)
        d, v, n = monthly_change(series, 12, asof) if series else (None, None, "수집 실패")
        A(f"{key}_yoy", f"{lab} 전년비", v, "%", 1, d, derived=True, note=n)
        return out

    if key == "unrate":
        A(key, lab, lt[1] if lt else None, "%", dec, lt[0] if lt else None, derived=False)
        d, v, n = (None, None, "수집 실패")
        if lt:
            prev = series.value_on(shift_month(lt[0], -1))
            d, v, n = (lt[0], None, "전월 결측") if prev is None else (lt[0], lt[1] - prev, "전월 대비")
        A(f"{key}_chg", f"{lab} 전월 대비 변화", v, "%p", 1, d, derived=True, note=n, signed=True)
        return out

    if key == "payrolls":
        d, v, n = (None, None, "수집 실패")
        if lt:
            prev = series.value_on(shift_month(lt[0], -1))
            d, v, n = (lt[0], None, "전월 결측") if prev is None else (lt[0], lt[1] - prev, "전월 대비 증감")
        A(f"{key}_chg", f"{lab} 전월 대비 증감", v, "천 명", 0, d, derived=True, note=n, signed=True)
        return out

    if key == "claims":
        A(key, lab, lt[1] if lt else None, "건", 0, lt[0] if lt else None, derived=False, note="최신 주")
        v4, n = None, "수집 실패"
        if lt:
            last4 = [v for d, v in series.valid() if d <= lt[0]][-4:]
            v4, n = (sum(last4) / 4.0, "최근 4주 평균") if len(last4) == 4 else (None, "4주 미만")
        A(f"{key}_4wk", f"{lab} 4주 평균", v4, "건", 0, lt[0] if lt else None, derived=True, note=n)
        return out

    if key in ("fed_upper", "fed_lower"):
        ch = last_change_date(series, asof) if series else None
        A(key, lab, lt[1] if lt else None, "%", dec, lt[0] if lt else None, derived=False,
          note=f"최근 변경일 {ch.isoformat()}" if ch else "")
        return out

    A(key, lab, lt[1] if lt else None, unit, dec, lt[0] if lt else None, derived=False)
    if key in ("ust2y", "ust10y", "ust30y", "hy_oas"):
        for days, tag in ((7, "1w"), (28, "4w")):
            d, v, n = daily_change(series, days, asof, "bp") if series else (None, None, "수집 실패")
            A(f"{key}_chg_{tag}_bp", f"{lab} {'1주' if tag == '1w' else '4주'} 변화", v, "bp", 0, d,
              derived=True, note=n, signed=True)
    if key == "vix":
        for days, tag in ((7, "1w"), (28, "4w")):
            d, v, n = daily_change(series, days, asof, "diff") if series else (None, None, "수집 실패")
            A(f"vix_chg_{tag}", f"VIX {'1주' if tag == '1w' else '4주'} 변화", v, "pt", 2, d,
              derived=True, note=n, signed=True)
    if key in ("wti", "sp500", "nasdaq"):
        for days, tag in ((7, "1w"), (28, "4w")):
            d, v, n = daily_change(series, days, asof, "pct") if series else (None, None, "수집 실패")
            A(f"{key}_chg_{tag}_pct", f"{lab} {'1주' if tag == '1w' else '4주'} 변화율", v, "%", 1, d,
              derived=True, note=n, signed=True)
    if key == "sp500":
        v, n = None, "수집 실패"
        if lt:
            window = [val for d, val in series.valid() if lt[0] - timedelta(days=365) <= d <= lt[0]]
            hi = max(window)
            v, n = pct_change(lt[1], hi), f"52주 고점 {hi:,.2f} 대비"
        A("sp500_from_52w_high_pct", "S&P 500 52주 고점 대비", v, "%", 1, lt[0] if lt else None,
          derived=True, note=n, signed=True)
    return out


def _quarter(d: date) -> str:
    return f"{d.year}년 {(d.month - 1) // 3 + 1}분기"


Fetcher = Callable[[str], Series]


def build_anchors(asof: date, fetcher: Fetcher | None = None,
                  keep: dict[str, Series] | None = None) -> tuple[list[Anchor], list[dict[str, Any]]]:
    """Fetch every configured series and build the anchor table.
    A failing series yields `unavailable` anchors plus a log entry; it never aborts the run."""
    specs = indicators()["series"]
    log_entries: list[dict[str, Any]] = []
    anchors: list[Anchor] = []
    client = None
    if fetcher is None:
        client = make_client()
        fetcher = lambda fid: fetch_series(fid, client)  # noqa: E731
    try:
        for spec in specs:
            try:
                s = fetcher(spec["fred_id"])
                if keep is not None:
                    keep[spec["fred_id"]] = s
                log_entries.append({"fred_id": spec["fred_id"], "status": "ok", "via": s.via,
                                    "n_obs": len(s.observations), "fetched_at_utc": s.fetched_at_utc})
            except (FredError, OSError, ValueError) as e:
                log.warning("series %s failed: %s", spec["fred_id"], e)
                s = None
                log_entries.append({"fred_id": spec["fred_id"], "status": "failed", "error": str(e)[:300]})
            anchors.extend(anchors_for_series(spec, s, asof))
    finally:
        if client is not None:
            client.close()
    return anchors, log_entries


def anchor_map(anchors: list[Anchor]) -> dict[str, Anchor]:
    return {a.anchor_id: a for a in anchors}


def anchors_table_text(anchors: list[Anchor]) -> str:
    """Compact table given to agents in prompts."""
    lines = ["anchor_id | 지표 | 값(표시) | 관측일 | 신선도 | 비고"]
    for a in anchors:
        lines.append(f"{a.anchor_id} | {a.label_ko} | {a.display} | {a.obs_date or '-'} | {a.freshness} | {a.note_ko}")
    return "\n".join(lines)
