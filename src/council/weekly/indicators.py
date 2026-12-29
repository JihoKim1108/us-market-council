"""경제지표 비교 화면(research-ui explorer.js)과 보고서 표가 함께 쓰는 자료. 한 번 받아 data/indicators.json에 저장한다."""
from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

from council.config import ROOT, settings
from council.data.fred import FredError, Series, fetch_series
from council.store import read_json, write_json

log = logging.getLogger(__name__)
PATH = ROOT / "data" / "indicators.json"
WEEK0, MONTH0 = date(2006, 1, 6), "2006-01"
GROUPS = ["주가와 이익", "금리", "물가", "고용", "경기", "신용과 변동성", "달러, 유가, 돈의 양"]
CORE = ("sp500", "ust10y", "ust2y", "core_pce", "unrate")       # 이 가운데 하나라도 없으면 보고서를 내지 않는다

# id, FRED, 이름, 묶음, 단위, 소수, 주기(w=일·주 자료를 주간으로, m=월), 계산, 변화 표시(pct=변화율, abs=차이)
SPEC = [
    ("sp500", "SP500", "S&P 500", 0, "", 0, "w", "level", "pct"),
    ("nasdaq", "NASDAQCOM", "나스닥 종합", 0, "", 0, "w", "level", "pct"),
    ("ust10y", "DGS10", "10년 국채 금리", 1, "%", 2, "w", "level", "abs"),
    ("ust2y", "DGS2", "2년 국채 금리", 1, "%", 2, "w", "level", "abs"),
    ("ust30y", "DGS30", "30년 국채 금리", 1, "%", 2, "w", "level", "abs"),
    ("fed", "DFF", "기준금리(실제 거래 평균)", 1, "%", 2, "w", "level", "abs"),
    ("real10y", "DFII10", "물가를 뺀 10년 금리", 1, "%", 2, "w", "level", "abs"),
    ("curve", "T10Y2Y", "10년−2년 금리차", 1, "%p", 2, "w", "level", "abs"),
    ("core_pce", "PCEPILFE", "근원 PCE 물가", 2, "%", 1, "m", "yoy", "abs"),
    ("core_cpi", "CPILFESL", "근원 소비자물가", 2, "%", 1, "m", "yoy", "abs"),
    ("cpi", "CPIAUCSL", "소비자물가", 2, "%", 1, "m", "yoy", "abs"),
    ("bei10y", "T10YIE", "10년 기대 물가상승률", 2, "%", 2, "w", "level", "abs"),
    ("wage", "CES0500000003", "시간당 임금", 2, "%", 1, "m", "yoy", "abs"),
    ("payrolls", "PAYEMS", "일자리 증감(3개월 평균)", 3, "만 명", 1, "m", "chg3", "abs"),
    ("unrate", "UNRATE", "실업률", 3, "%", 1, "m", "level", "abs"),
    ("claims", "ICSA", "새 실업수당 신청(4주 평균)", 3, "만 건", 1, "w", "avg4", "abs"),
    ("gdp", "A191RL1Q225SBEA", "실질 GDP 성장률(연율)", 4, "%", 1, "q", "level", "abs"),
    ("retail", "RSAFS", "소매판매", 4, "%", 1, "m", "yoy", "abs"),
    ("indpro", "INDPRO", "산업생산", 4, "%", 1, "m", "yoy", "abs"),
    ("housing", "HOUST", "주택 착공(연율)", 4, "천 채", 0, "m", "level", "abs"),
    ("sentiment", "UMCSENT", "소비자심리(미시간대)", 4, "", 1, "m", "level", "abs"),
    ("baa", "BAA10Y", "회사채 가산금리(Baa)", 5, "%p", 2, "w", "level", "abs"),
    ("hy", "BAMLH0A0HYM2", "하이일드 가산금리", 5, "%p", 2, "w", "level", "abs"),
    ("vix", "VIXCLS", "변동성지수(VIX)", 5, "", 1, "w", "level", "abs"),
    ("nfci", "NFCI", "금융여건지수(시카고 연준)", 5, "", 2, "w", "level", "abs"),
    ("usd", "DTWEXBGS", "달러지수(주요 교역국)", 6, "", 1, "w", "level", "pct"),
    ("wti", "DCOILWTICO", "유가(WTI)", 6, "달러", 1, "w", "level", "pct"),
    ("walcl", "WALCL", "연준 자산", 6, "조 달러", 2, "w", "trn", "abs"),
    ("m2", "M2SL", "통화량(M2)", 6, "%", 1, "m", "yoy", "abs"),
]
SETS = [
    {"id": "main", "name": "주가와 금리", "why": "금리가 오르면 같은 이익에도 주가가 낮아지는 쪽으로 힘이 실립니다. 펀드매니저 설문에서도 10년 금리를 주식과 채권 사이를 옮길 기준으로 꼽습니다.",
     "panels": [{"title": "S&P 500", "ids": ["sp500"]}, {"title": "금리(%)", "ids": ["ust10y", "real10y"]}]},
    {"id": "curve", "name": "장단기 금리", "why": "2년 금리는 연준의 다음 결정을, 10년 금리는 먼 앞날의 성장과 물가를 반영합니다. 차이가 0 아래로 내려간 뒤 침체가 온 때가 많았습니다.",
     "panels": [{"title": "국채 금리(%)", "ids": ["ust10y", "ust2y"]}, {"title": "10년 − 2년(%p)", "ids": ["curve"]}]},
    {"id": "inflation", "name": "물가와 연준", "why": "연준은 근원 PCE 물가를 2%에 맞추려고 금리를 정합니다.",
     "panels": [{"title": "물가, 1년 전 대비(%)", "ids": ["core_pce", "core_cpi"], "ref": 2, "ref_label": "연준 목표 2%"}, {"title": "금리(%)", "ids": ["fed", "ust2y"]}]},
    {"id": "jobs", "name": "고용", "why": "고용 보고서는 금리 시장을 가장 크게 움직이는 발표입니다.",
     "panels": [{"title": "일자리 증감, 3개월 평균(만 명)", "ids": ["payrolls"]}, {"title": "실업률(%)", "ids": ["unrate"]}, {"title": "새 실업수당 신청, 4주 평균(만 건)", "ids": ["claims"]}]},
    {"id": "credit", "name": "신용과 변동성", "why": "기업이 국채보다 얼마나 비싸게 돈을 빌리는지 보여 줍니다. 위기 때 가장 먼저 벌어집니다.",
     "panels": [{"title": "국채보다 더 내는 금리(%p)", "ids": ["baa", "hy"]}, {"title": "변동성지수(VIX)", "ids": ["vix"]}]},
    {"id": "growth", "name": "경기", "why": "소비와 생산이 실제로 늘고 있는지 봅니다.",
     "panels": [{"title": "1년 전 대비(%)", "ids": ["retail", "indpro"]}, {"title": "소비자심리(미시간대)", "ids": ["sentiment"]}]},
    {"id": "dollar", "name": "달러와 유가", "why": "달러가 강해지면 해외 매출이 많은 기업의 이익이 줄고, 유가는 물가로 이어집니다.",
     "panels": [{"title": "달러지수", "ids": ["usd"]}, {"title": "유가(WTI, 달러)", "ids": ["wti"]}]},
    {"id": "liquidity", "name": "돈의 양", "why": "연준 자산과 금융여건은 시장에 돈이 풀리는지 조이는지 보여 줍니다. 금융여건은 0보다 높으면 평소보다 빡빡합니다.",
     "panels": [{"title": "연준 자산(조 달러)", "ids": ["walcl"]}, {"title": "금융여건지수", "ids": ["nfci"], "ref": 0, "ref_label": "평소 수준"}]},
]


def _shift(ym: str, k: int) -> str:
    n = int(ym[:4]) * 12 + int(ym[5:7]) - 1 + k
    return f"{n // 12}-{n % 12 + 1:02d}"


def _transform(obs: list[tuple[date, float]], how: str) -> list[tuple[date, float]]:
    if how == "level":
        return obs
    if how == "trn":
        return [(d, v / 1e6) for d, v in obs]
    if how == "avg4":
        return [(obs[i][0], sum(v for _, v in obs[i - 3:i + 1]) / 40000) for i in range(3, len(obs))]
    by = {d.isoformat()[:7]: v for d, v in obs}
    if how == "yoy":
        return [(d, (v / by[_shift(d.isoformat()[:7], -12)] - 1) * 100) for d, v in obs if _shift(d.isoformat()[:7], -12) in by]
    if how == "chg3":
        return [(d, (v - by[_shift(d.isoformat()[:7], -3)]) / 30) for d, v in obs if _shift(d.isoformat()[:7], -3) in by]
    raise ValueError(how)


def _weekly(obs: list[tuple[date, float]], end: date, n: int, digits: int) -> list[float | None]:
    """end에서 7일씩 거슬러 올라간 날짜마다, 그날까지의 마지막 값(10일 안)."""
    out: list[float | None] = []
    i = 0
    for k in range(n):
        d = end - timedelta(days=7 * (n - 1 - k))
        while i < len(obs) and obs[i][0] <= d:
            i += 1
        ok = i > 0 and (d - obs[i - 1][0]).days <= 10
        out.append(round(obs[i - 1][1], digits) if ok else None)
    return out


def _ago(obs: list[tuple[date, float]], days: int, digits: int) -> float | None:
    """그 계열의 마지막 관측일에서 days일 전(그날까지의 마지막 값)."""
    d = obs[-1][0] - timedelta(days=days)
    old = [v for x, v in obs[-40:] if x <= d]
    return round(old[-1], digits) if old else None


def recessions(obs: list[tuple[date, float]]) -> list[list[str]]:
    out, start = [], None
    for d, v in obs:
        if d.year < 2006:
            continue
        if v == 1 and start is None:
            start = d.isoformat()
        elif v == 0 and start:
            out.append([start, d.isoformat()])
            start = None
    return out


def collect(asof: date, get: Callable[[str], Series] | None = None, db: Path | None = None) -> dict:
    """모든 계열을 받아 화면용 자료를 만든다. 실패한 계열은 빠지고 failed에 적힌다."""
    get = get or fetch_series
    raw: dict[str, list[tuple[date, float]]] = {}
    failed = []
    for sid, fid, *_ in [*SPEC, ("rec", "USREC")]:
        try:
            raw[sid] = [(d, v) for d, v in get(fid).valid() if d <= asof]
        except (FredError, OSError, ValueError) as e:
            log.warning("indicator %s failed: %s", fid, e)
            failed.append(sid)
    if any(k not in raw or not raw[k] for k in CORE):
        raise FredError(f"보고서에 꼭 필요한 지표를 받지 못함: {', '.join(k for k in CORE if not raw.get(k))}")
    end = raw["sp500"][-1][0]
    n = (end - WEEK0).days // 7 + 1
    last_m = max(raw[s[0]][-1][0].isoformat()[:7] for s in SPEC if s[6] == "m" and raw.get(s[0]))
    months = [MONTH0]
    while months[-1] < last_m:
        months.append(_shift(months[-1], 1))
    series = []
    for sid, fid, name, g, unit, d, freq, how, k in SPEC:
        if not raw.get(sid):
            continue
        obs = _transform(raw[sid], how)
        if freq == "w":
            obs = [o for o in obs if o[0] <= end]          # 최신값, 1주 변화, 기준일이 모두 같은 날을 가리키게 한다
            v = _weekly(obs, end, n, max(d, 2))
        else:
            by = {_shift(x.isoformat()[:7], 2 if freq == "q" else 0): y for x, y in obs}          # 분기 값은 그 분기의 마지막 달에 둔다
            v = [None if m not in by else round(by[m], max(d, 2)) for m in months]
        series.append({"id": sid, "n": name, "g": g, "u": unit, "d": d, "src": "FactSet" if sid == "pe" else "FRED", "f": {"w": "주", "m": "월", "q": "분기"}[freq],
                       "x": "w" if freq == "w" else "m", "k": k, "v": v, "obs": obs[-1][0].isoformat(), "wk": _ago(obs, 7, max(d, 2)) if freq == "w" else None})
    pe = _pe(db, end, n)
    if pe:
        series.insert(2, pe)
    return {"asof": asof.isoformat(), "end": end.isoformat(), "failed": failed, "recess": recessions(raw.get("rec", [])),
            "grids": {"w": {"week": (end - timedelta(days=7 * (n - 1))).isoformat()}, "m": {"month": MONTH0}}, "series": series}


def _pe(db: Path | None, end: date, n: int) -> dict | None:
    db = db or ROOT / settings()["paths"]["db_path"]
    if not Path(db).exists():
        return None
    with sqlite3.connect(db) as c:
        try:
            rows = c.execute("select report_date, fwd_pe from earnings_snapshots where fwd_pe is not null and report_date <= ? order by 1", (end.isoformat(),)).fetchall()
        except sqlite3.OperationalError:
            return None
    if len(rows) < 2:
        return None
    return {"id": "pe", "n": "S&P 500 PER(앞으로 1년 이익)", "g": 0, "u": "배", "d": 1, "src": "FactSet", "f": "주", "x": "w", "k": "abs",
            "v": _weekly([(date.fromisoformat(d), v) for d, v in rows], end, n, 1), "obs": rows[-1][0], "wk": rows[-2][1]}


def refresh(asof: date, get=None, db: Path | None = None, path: Path = PATH) -> dict:
    d = collect(asof, get, db)
    old = read_json(path) or {}
    have = {s["id"] for s in d["series"]}
    for s in old.get("series", []):                    # 이번에 못 받은 계열은 지난 값을 자리만 맞춰 이어 쓴다
        if s["id"] in d["failed"] and s["id"] not in have:
            shift = (date.fromisoformat(d["end"]) - date.fromisoformat(old["end"])).days // 7 if s["x"] == "w" else 0
            d["series"].append({**s, "v": s["v"] + [None] * shift})
    d["series"].sort(key=lambda s: s["g"])
    write_json(path, d)
    return d


def payload(d: dict) -> dict:
    return {"grids": d["grids"], "groups": GROUPS, "recess": d["recess"], "sets": SETS, "series": [{k: v for k, v in s.items() if k not in ("obs", "wk")} for s in d["series"]]}


def cut(d: dict, sets: tuple[str, ...], years: int = 3) -> dict:
    """보고서에 함께 저장하는 작은 자료: 그 주에 보이던 그대로 남긴다."""
    use = [s for s in SETS if s["id"] in sets]
    ids = {i for s in use for p in s["panels"] for i in p["ids"]}
    nw, nm = years * 53 + 1, years * 12 + 2
    w0 = date.fromisoformat(d["grids"]["w"]["week"])
    lw = max(len(s["v"]) for s in d["series"] if s["x"] == "w")
    lm = max(len(s["v"]) for s in d["series"] if s["x"] == "m")
    ser = [{**{k: v for k, v in s.items() if k not in ("obs", "wk")}, "v": s["v"][max(0, lw - nw):] if s["x"] == "w" else s["v"][max(0, lm - nm):]} for s in d["series"] if s["id"] in ids]
    return {"grids": {"w": {"week": (w0 + timedelta(days=7 * max(0, lw - nw))).isoformat()}, "m": {"month": _shift(MONTH0, max(0, lm - nm))}},
            "groups": GROUPS, "recess": d["recess"], "sets": use, "series": ser}


def dump(p: dict) -> str:
    return json.dumps(p, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
