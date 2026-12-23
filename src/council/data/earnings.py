"""S&P 500 earnings & valuation anchors from FactSet Earnings Insight (public weekly PDF). RV-08.

Only numbers are extracted (forward 12-month P/E and its 5/10-year averages, index close used by
the report, quarterly EPS growth estimate, share of positive EPS surprises, guidance counts, the
"forward EPS change since quarter end"). No sentences or charts are reproduced. Each weekly
snapshot is stored in SQLite so that the 4-week forward-EPS change and P/E history are computed
here, by code. See docs/DECISIONS.md D-025 for the source decision and terms check.
"""
from __future__ import annotations

import io
import logging
import re
import sqlite3
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

from council.config import settings
from council.numfmt import fmt_value
from council.schemas import Anchor

log = logging.getLogger(__name__)

BASE = ("https://advantage.factset.com/hubfs/Website/Resources%20Section/Research%20Desk/"
        "Earnings%20Insight/EarningsInsight_{d}.pdf")
SOURCE_NAME = "FactSet Earnings Insight"
FRESH_DAYS = 10          # weekly source: stale after 10 days (B2-4)
MONTHS = {m: i for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August",
                                       "September", "October", "November", "December"], start=1)}

DDL = """CREATE TABLE IF NOT EXISTS earnings_snapshots (
    report_date TEXT PRIMARY KEY, source_url TEXT, fetched_at_utc TEXT,
    fwd_pe REAL, pe_5y REAL, pe_10y REAL, index_close REAL, fwd_eps_implied REAL,
    since_qe_pct REAL, qe_date TEXT, q_label TEXT, q_growth REAL,
    surprise_q TEXT, surprise_pos_pct REAL, guid_q TEXT, guid_neg INTEGER, guid_pos INTEGER)"""


class EarningsError(RuntimeError):
    pass


@dataclass
class Snapshot:
    report_date: str
    source_url: str
    fetched_at_utc: str
    fwd_pe: float
    pe_5y: float | None
    pe_10y: float | None
    index_close: float | None
    fwd_eps_implied: float | None
    since_qe_pct: float | None
    qe_date: str | None
    q_label: str | None
    q_growth: float | None
    surprise_q: str | None
    surprise_pos_pct: float | None
    guid_q: str | None
    guid_neg: int | None
    guid_pos: int | None


# ------------------------------------------------------------------ parsing
def _f(s: str | None) -> float | None:
    if s is None:
        return None
    return float(s.replace(",", "").rstrip("."))


def _search(pat: str, text: str):
    return re.search(pat, text, re.S)


def pdf_text(data: bytes) -> str:
    import pypdf
    reader = pypdf.PdfReader(io.BytesIO(data))
    return "\n".join((p.extract_text() or "") for p in reader.pages)


def _index_close(t: str) -> re.Match | None:
    """Index close used by the report. The phrase 'closing price of N' also appears for the analysts'
    12-month bottom-up *target* ('will have a closing price of 9,045.40 in 12 months', Dec 11 2026 edition),
    so prefer the 'target is X% above/below the closing price of N' sentence and never take a value that is
    followed by 'in 12 months' or that equals the bottom-up target price."""
    m = _search(r"(?:above|below) (?:yesterday[’']s |the )?closing price of ([\d,]+\.\d+)", t)
    if m is None:
        m = _search(r"closing price of ([\d,]+\.\d+)(?! in 12 months)", t)
    if m is None:
        return None
    target = _search(r"bottom-up target price for the S&P 500 (?:is|was) ([\d,]+\.\d+)", t)
    if target and target.group(1) == m.group(1):
        return None
    return m


def parse_report(text: str, source_url: str, fetched_at_utc: str) -> Snapshot:
    t = re.sub(r"\s+", " ", text)
    m = _search(r"(January|February|March|April|May|June|July|August|September|October|November|December) (\d{1,2}), (\d{4})", t)
    if not m:
        raise EarningsError("report date not found")
    rdate = date(int(m.group(3)), MONTHS[m.group(1)], int(m.group(2)))
    pe = _search(r"forward 12-month P/E ratio for the S&P 500 is ([\d.]+)", t)
    if not pe:
        raise EarningsError("forward P/E not found")
    fwd_pe = _f(pe.group(1))
    val = _search(r"P/E ratio is (?:above|below|equal to) the 5-year average(?: of)? \(?(\d+(?:\.\d+)?)\)? and "
                  r"(?:above|below|equal to) the 10-year average(?: of)? \(?(\d+(?:\.\d+)?)", t)
    p5 = val.group(1) if val else None
    p10 = val.group(2) if val else None
    close = _index_close(t)
    rev = _search(r"forward 12-month EPS estimate has (increased|decreased) by ([\d.]+)%", t)
    qe = _search(r"Since the end of the \w+ quarter \((\w+) (\d{1,2})\)", t)
    gr = _search(r"For (Q\d \d{4}), the (estimated|blended) \(year-over-year\) earnings growth rate for the S&P 500 is (-?[\d.]+)%", t)
    sp = _search(r"For (Q\d \d{4}) \(with \d+% of S&P 500 companies reporting actual results\), (\d+)% of S&P 500 companies have reported a positive EPS surprise", t)
    gd = _search(r"For (Q\d \d{4}), (\d+) S&P 500 companies have issued negative EPS guidance and (\d+) S&P 500 companies have issued positive", t)
    since = None
    if rev:
        since = _f(rev.group(2)) * (1 if rev.group(1) == "increased" else -1)
    qe_date = None
    if qe and qe.group(1) in MONTHS:
        y = rdate.year if MONTHS[qe.group(1)] <= rdate.month else rdate.year - 1
        qe_date = date(y, MONTHS[qe.group(1)], int(qe.group(2))).isoformat()
    idx = _f(close.group(1)) if close else None
    return Snapshot(
        report_date=rdate.isoformat(), source_url=source_url, fetched_at_utc=fetched_at_utc,
        fwd_pe=fwd_pe, pe_5y=_f(p5), pe_10y=_f(p10),
        index_close=idx, fwd_eps_implied=(idx / fwd_pe) if idx and fwd_pe else None,
        since_qe_pct=since, qe_date=qe_date,
        q_label=(gr.group(1) + (" 실적·추정 혼합" if gr.group(2) == "blended" else " 추정")) if gr else None,
        q_growth=_f(gr.group(3)) if gr else None,
        surprise_q=sp.group(1) if sp else None, surprise_pos_pct=_f(sp.group(2)) if sp else None,
        guid_q=gd.group(1) if gd else None, guid_neg=int(gd.group(2)) if gd else None,
        guid_pos=int(gd.group(3)) if gd else None)


# ------------------------------------------------------------------ fetching
def candidate_urls(asof: date, days: int = 13) -> list[str]:
    out = []
    for k in range(days + 1):
        d = asof - timedelta(days=k)
        tag = d.strftime("%m%d%y")
        out += [BASE.format(d=tag), BASE.format(d=tag + "A")]
    return out


Getter = Callable[[str], bytes | None]   # url -> PDF bytes, None when not found


def http_getter() -> Getter:
    s = settings()["fred"]
    client = httpx.Client(timeout=float(s["timeout_seconds"]), follow_redirects=True,
                          headers={"User-Agent": s["user_agent"]})

    def get(url: str) -> bytes | None:
        r = client.get(url)
        if r.status_code == 404:
            return None
        if r.status_code != 200 or not r.content.startswith(b"%PDF"):
            raise EarningsError(f"HTTP {r.status_code} {r.headers.get('content-type', '')} for {url}")
        return r.content
    return get


def fetch_latest(asof: date, get: Getter, text_of: Callable[[bytes], str] = pdf_text) -> Snapshot:
    """Newest edition published on or before `asof` (looks back 13 days)."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for url in candidate_urls(asof):
        data = get(url)
        if data is None:
            continue
        try:
            text = text_of(data)
        except Exception as e:  # pypdf raises several unrelated error types on damaged files
            raise EarningsError(f"PDF unreadable: {type(e).__name__}: {e}") from e
        snap = parse_report(text, url, now)
        if snap.report_date <= asof.isoformat():
            return snap
    raise EarningsError(f"no Earnings Insight edition found within 13 days before {asof}")


# ------------------------------------------------------------------ history
def connect(db: Path) -> sqlite3.Connection:
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db)
    con.execute(DDL)
    return con


def save(con: sqlite3.Connection, s: Snapshot) -> None:
    d = asdict(s)
    con.execute(f"INSERT OR REPLACE INTO earnings_snapshots ({','.join(d)}) VALUES ({','.join('?' * len(d))})",
                list(d.values()))
    con.commit()


def history(con: sqlite3.Connection, upto: str) -> list[Snapshot]:
    cols = [c[1] for c in con.execute("PRAGMA table_info(earnings_snapshots)")]
    rows = con.execute("SELECT * FROM earnings_snapshots WHERE report_date <= ? ORDER BY report_date", (upto,)).fetchall()
    return [Snapshot(**dict(zip(cols, r))) for r in rows]


MAX_WEEKLY_EPS_JUMP_PCT = 5.0   # FactSet forward EPS rarely moves more than ~1-2% in a week


def implausible_eps_jump(prev: list[Snapshot], snap: Snapshot) -> str | None:
    """Reject an implied EPS (index / P/E) that moves far more than FactSet's own 'change since quarter
    end' series allows: that means the index close was misread, not that earnings moved."""
    if not snap.fwd_eps_implied:
        return None
    base = [h for h in prev if h.report_date < snap.report_date and h.fwd_eps_implied]
    if not base:
        return None
    b = base[-1]
    jump = (snap.fwd_eps_implied / b.fwd_eps_implied - 1) * 100
    expected = None
    if snap.qe_date and b.qe_date == snap.qe_date and snap.since_qe_pct is not None and b.since_qe_pct is not None:
        expected = ((1 + snap.since_qe_pct / 100) / (1 + b.since_qe_pct / 100) - 1) * 100
    gap = abs(jump - expected) if expected is not None else abs(jump)
    if gap > MAX_WEEKLY_EPS_JUMP_PCT:
        return (f"{b.report_date}→{snap.report_date} implied EPS {jump:+.1f}%"
                + (f" vs FactSet revision {expected:+.1f}%" if expected is not None else "")
                + f" (index close {snap.index_close})")
    return None


def eps_change_4w(hist: list[Snapshot]) -> tuple[float | None, str]:
    """Forward-EPS 4-week change (proxy for the direction of estimate revisions).
    Same quarter base: chain FactSet's 'change since quarter end' (precise to 0.1%).
    Otherwise: index close ÷ forward P/E (P/E rounding ±0.3%)."""
    if not hist:
        return None, "산출 불가(이력 0주)"
    cur = hist[-1]
    target = date.fromisoformat(cur.report_date) - timedelta(days=28)
    base = [h for h in hist if date.fromisoformat(h.report_date) <= target + timedelta(days=3)]
    weeks = len(hist)
    if not base or date.fromisoformat(base[-1].report_date) < target - timedelta(days=4):
        return None, f"산출 불가(이력 {weeks}주)"
    b = base[-1]
    if cur.qe_date and b.qe_date == cur.qe_date and cur.since_qe_pct is not None and b.since_qe_pct is not None:
        v = ((1 + cur.since_qe_pct / 100) / (1 + b.since_qe_pct / 100) - 1) * 100
        return v, f"{b.report_date} 대비 · 분기말({cur.qe_date}) 대비 변화율을 연결해 계산"
    if cur.fwd_eps_implied and b.fwd_eps_implied:
        return (cur.fwd_eps_implied / b.fwd_eps_implied - 1) * 100, f"{b.report_date} 대비 · 지수÷선행 P/E로 역산(±0.3%)"
    return None, f"산출 불가(이력 {weeks}주)"


# ------------------------------------------------------------------ anchors
def _anchor(aid: str, label: str, value: float | None, unit: str, dec: int, snap: Snapshot | None, asof: date,
            note: str = "", signed: bool = False, source_url: str | None = None) -> Anchor:
    obs = snap.report_date if snap else None
    fresh = "unavailable"
    if value is not None and obs:
        fresh = "fresh" if (asof - date.fromisoformat(obs)).days <= FRESH_DAYS else "stale"
    return Anchor(anchor_id=aid, series_key=aid, fred_id="FACTSET_EI", label_ko=label,
                  value=None if value is None else round(value, 6), unit=unit, decimals=dec,
                  display=fmt_value(value, unit, dec, signed=signed), obs_date=obs,
                  fetched_at_utc=snap.fetched_at_utc if snap else None,
                  source_url=source_url or (snap.source_url if snap else "https://insight.factset.com/"),
                  frequency="weekly", freshness=fresh, derived=True, note_ko=note,
                  source_name=SOURCE_NAME, released_at=obs)


def build_earnings_anchors(asof: date, db: Path, get: Getter | None = None, real10y: float | None = None,
                           text_of: Callable[[bytes], str] = pdf_text) -> tuple[list[Anchor], dict]:
    """Fetch the newest edition, store the snapshot, build anchors from stored history.
    A failure yields unavailable anchors (never aborts the run)."""
    con = connect(db)
    log_entry: dict = {"source": SOURCE_NAME, "status": "ok"}
    try:
        snap = fetch_latest(asof, get or http_getter(), text_of)
        bad = implausible_eps_jump(history(con, snap.report_date), snap)
        if bad:
            log.warning("implied forward EPS rejected: %s", bad)
            log_entry["eps_rejected"] = bad
            snap.index_close = None
            snap.fwd_eps_implied = None
        save(con, snap)
        log_entry.update(report_date=snap.report_date, url=snap.source_url)
    except (EarningsError, httpx.HTTPError, OSError, ValueError) as e:
        log.warning("earnings source failed: %s", e)
        log_entry.update(status="failed", error=str(e)[:300])
    hist = history(con, asof.isoformat())
    con.close()
    s = hist[-1] if hist else None
    if s and (asof - date.fromisoformat(s.report_date)).days > 30:
        s = None
    chg, chg_note = eps_change_4w(hist) if s else (None, "수집 실패")
    pe_hist = [h.fwd_pe for h in hist]
    ey = (100.0 / s.fwd_pe) if s and s.fwd_pe else None
    erp = (ey - real10y) if ey is not None and real10y is not None else None
    src = f"{SOURCE_NAME} {s.report_date}" if s else SOURCE_NAME
    A = []
    A.append(_anchor("fwd_pe", "S&P 500 선행 12개월 P/E", s.fwd_pe if s else None, "배", 1, s, asof,
                     note=f"{src} · 저장 이력 {len(pe_hist)}주"))
    A.append(_anchor("fwd_pe_5y_avg", "S&P 500 선행 P/E 5년 평균", s.pe_5y if s else None, "배", 1, s, asof, note=src))
    A.append(_anchor("fwd_pe_10y_avg", "S&P 500 선행 P/E 10년 평균", s.pe_10y if s else None, "배", 1, s, asof, note=src))
    A.append(_anchor("fwd_eps", "S&P 500 선행 12개월 EPS(지수÷선행 P/E 역산)", s.fwd_eps_implied if s else None,
                     "달러", 2, s, asof, note=(f"{src} · 지수 {s.index_close:,.2f} ÷ P/E {s.fwd_pe:.1f}"
                                              if s and s.index_close else src)))
    A.append(_anchor("fwd_eps_chg_4w_pct", "선행 EPS 4주 변화율(이익 수정 방향 대용치)", chg, "%", 1, s, asof,
                     note=chg_note, signed=True))
    A.append(_anchor("eps_growth_q", f"S&P 500 분기 EPS 증가율({s.q_label})" if s and s.q_label
                     else "S&P 500 분기 EPS 증가율", s.q_growth if s else None, "%", 1, s, asof,
                     note=f"{src} · 전년동기비" if s else src, signed=True))
    A.append(_anchor("eps_surprise_pos_pct", f"EPS 예상 상회 기업 비율({s.surprise_q})" if s and s.surprise_q
                     else "EPS 예상 상회 기업 비율", s.surprise_pos_pct if s else None, "%", 0, s, asof, note=src))
    A.append(_anchor("guidance_neg", f"부정적 EPS 가이던스 기업 수({s.guid_q})" if s and s.guid_q
                     else "부정적 EPS 가이던스 기업 수", s.guid_neg if s else None, "개", 0, s, asof, note=src))
    A.append(_anchor("guidance_pos", f"긍정적 EPS 가이던스 기업 수({s.guid_q})" if s and s.guid_q
                     else "긍정적 EPS 가이던스 기업 수", s.guid_pos if s else None, "개", 0, s, asof, note=src))
    A.append(_anchor("erp_proxy", "주식 위험 프리미엄 대용치(선행 이익수익률 − 10년 실질금리)", erp, "%p", 2, s, asof,
                     note=(f"선행 이익수익률 {ey:.2f}% − 10년 실질금리 {real10y:.2f}% (대용치)"
                           if erp is not None else "선행 P/E 또는 10년 실질금리 없음")))
    log_entry["history_weeks"] = len(hist)
    return A, log_entry


def add_earnings_anchors(anchors: list[Anchor], asof: date, db: Path, get: Getter | None = None,
                         text_of: Callable[[bytes], str] = pdf_text) -> tuple[list[Anchor], dict]:
    """Append the earnings/valuation anchors to a FRED anchor table (ERP proxy uses its real10y)."""
    real = next((a.value for a in anchors if a.anchor_id == "real10y"), None)
    extra, entry = build_earnings_anchors(asof, db, get=get, real10y=real, text_of=text_of)
    return anchors + extra, entry


def backfill(dates: list[date], db: Path, get: Getter | None = None,
             text_of: Callable[[bytes], str] = pdf_text) -> list[dict]:
    """Store past editions (exact publication dates) so 4-week changes are available from the first run."""
    get = get or http_getter()
    con = connect(db)
    out = []
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        for d in dates:
            tag = d.strftime("%m%d%y")
            row = {"date": d.isoformat(), "status": "not_found"}
            for url in (BASE.format(d=tag), BASE.format(d=tag + "A")):
                try:
                    data = get(url)
                    if data is None:
                        continue
                    snap = parse_report(text_of(data), url, now)
                except Exception as e:  # recorded per edition, never aborts the loop
                    row = {"date": d.isoformat(), "status": "failed", "error": f"{type(e).__name__}: {str(e)[:160]}"}
                    break
                save(con, snap)
                row = {"date": d.isoformat(), "status": "ok", "report_date": snap.report_date, "fwd_pe": snap.fwd_pe}
                break
            out.append(row)
    finally:
        con.close()
    return out
