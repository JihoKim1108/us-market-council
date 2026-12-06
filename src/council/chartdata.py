"""Chart data for the four core charts (RV-13), computed at run time and stored as charts.json.

Series are sampled weekly (last valid observation on or before each Friday) for 52 weeks so the
site build never needs the network. Forward EPS comes from the stored FactSet snapshots."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

FRED_URL = "https://fred.stlouisfed.org/series/"
WEEKS = 52


def fridays(asof: date, n: int = WEEKS) -> list[date]:
    last = asof - timedelta(days=(asof.weekday() - 4) % 7)
    return [last - timedelta(weeks=k) for k in range(n, -1, -1)]


def weekly(series, asof: date) -> list[list]:
    if series is None:
        return []
    obs = series.valid()
    out, i = [], 0
    for f in fridays(asof):
        while i < len(obs) and obs[i][0] <= f:
            i += 1
        if i:
            d, v = obs[i - 1]
            if (f - d).days <= 10:
                out.append([f.isoformat(), round(float(v), 4)])
    return out


def build(raw: dict[str, Any], asof: date, db: Path | None) -> dict[str, Any]:
    def s(fid: str, label: str, unit: str, dec: int) -> dict:
        ser = raw.get(fid)
        pts = weekly(ser, asof)
        return {"id": fid, "label": label, "unit": unit, "decimals": dec, "points": pts,
                "source": f"FRED {fid}", "source_url": FRED_URL + fid,
                "last_obs": ser.valid()[-1][0].isoformat() if ser is not None and ser.valid() else None}

    eps = {"id": "fwd_eps", "label": "선행 12개월 EPS", "unit": "달러", "decimals": 2, "points": [],
           "source": "FactSet Earnings Insight(지수÷선행 P/E 역산)", "source_url": "https://insight.factset.com/",
           "last_obs": None}
    if db is not None and Path(db).exists():
        from council.data.earnings import connect, history
        con = connect(Path(db))
        hist = [h for h in history(con, asof.isoformat()) if h.fwd_eps_implied]
        con.close()
        lo = (asof - timedelta(weeks=WEEKS)).isoformat()
        eps["points"] = [[h.report_date, round(h.fwd_eps_implied, 2)] for h in hist if h.report_date >= lo]
        eps["last_obs"] = hist[-1].report_date if hist else None
    return {
        "asof": asof.isoformat(), "weeks": WEEKS,
        "rates": [s("DGS10", "10년물", "%", 2), s("DFII10", "10년 실질금리", "%", 2)],
        "risk": [s("BAMLH0A0HYM2", "하이일드 스프레드", "%p", 2), s("VIXCLS", "VIX", "pt", 1)],
        "equity": [s("SP500", "S&P 500", "pt", 0), eps],
        "policy": [s("DFEDTARU", "기준금리 상단", "%", 2), s("DGS2", "2년물", "%", 2), s("DGS10", "10년물", "%", 2)],
    }
