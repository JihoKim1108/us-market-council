"""미국 주간 보고서: 숫자와 표는 코드가 만들고, AI는 그 사실을 문장으로만 옮긴다."""
from __future__ import annotations

import logging
import re
from datetime import date
from pathlib import Path
from typing import Any

from council import calendar as calmod
from council.config import ROOT, agent_ids, settings
from council.context.brief import BRIEF_TOOLS, brief_text, make_brief
from council.context.moves import explain_moves
from council.data.anchors import build_anchors
from council.data.earnings import add_earnings_anchors
from council.debate import Ctx, commit_sha, get_backend, now_utc, validated_call
from council.llm.base import AuthError
from council.prompts import render
from council.schemas import Anchor, WeeklyText
from council.store import read_json, write_json
from council.timing import TimingContext, annotate_released
from council.validate import iter_text_fields
from council.weekly import indicators

log = logging.getLogger(__name__)
DIR = ROOT / "data" / "reports"
MOCK_DIR = ROOT / "data" / "reports_mock"
SECTIONS = {
    "rates": ("금리와 물가", ["ust10y", "ust2y", "real10y", "curve", "fed", "core_pce", "core_cpi", "bei10y"]),
    "growth": ("고용과 경기", ["payrolls", "unrate", "claims", "wage", "retail", "indpro", "gdp", "sentiment"]),
    "earnings": ("기업 이익과 주가 수준", ["sp500", "nasdaq", "pe"]),
    "credit": ("신용, 변동성, 달러, 유가", ["baa", "hy", "vix", "nfci", "usd", "wti"]),
}
EARN = (("fwd_pe_10y_avg", "PER 10년 평균"), ("fwd_eps", "앞으로 1년 주당이익"), ("fwd_eps_chg_4w_pct", "주당이익 전망의 4주 변화"), ("eps_growth_q", "이번 분기 이익 증가율(추정)"),
        ("guidance_neg", "이익 전망을 낮춘 기업"), ("guidance_pos", "이익 전망을 높인 기업"))
OPINION_RE = re.compile(r"비우호|우호적|비중|(?<!순)매수|(?<!순)매도|유리[하한]|불리[하한]|매력|바람직|주의(?:해야|가 필요)|우려(?:된|됩|스)|해야 (?:한|합)|(?:예상|전망)(?:된다|됩니다|입니다)|할 것(?:이다|입니다|으로)|보일 것")
MINUS = "−"


def num(v: float, d: int, sign: bool = False) -> str:
    s = f"{abs(v):,.{d}f}"
    zero = not re.search(r"[1-9]", s)
    return (MINUS if v < 0 and not zero else "+" if sign and v > 0 and not zero else "") + s


def val(s: dict, v: float) -> str:
    u = s["u"]
    return "$" + num(v, s["d"]) if u == "달러" else num(v, s["d"]) + ("" if not u else u if u in ("%", "%p", "배") else (" " + u if u == "조 달러" else u))


def _last(s: dict) -> int:
    return max(i for i, v in enumerate(s["v"]) if v is not None)


def _back(s: dict, i: int, k: int) -> float | None:
    """k칸 앞의 값. 비어 있으면(2025년 10월 물가처럼) 없음."""
    return s["v"][i - k] if i - k >= 0 else None


def row(s: dict) -> dict:
    """표 한 줄: 최신, 직전(주간 자료는 1주 전, 월간은 한 달 전), 1년 전, 10년 중 위치."""
    i, wk, q = _last(s), s["x"] == "w", s["f"] == "분기"
    now, prev, y = s["v"][i], s["wk"] if wk else _back(s, i, 3 if q else 1), _back(s, i, 52 if wk else 12)
    w = [v for v in s["v"][max(0, i - (520 if wk else 120)):i + 1] if v is not None]
    below = sum(v <= now for v in w) / len(w) * 100
    rate = s["u"] in ("%", "%p")

    def chg(b: float | None, short: bool) -> tuple[str, float | None]:
        if b is None:
            return "—", None
        if s["k"] == "pct":
            x = (now / b - 1) * 100
            return num(x, 1, True) + "%", x
        x = now - b
        if rate and wk and short:
            return num(x * 100, 0, True) + "bp", x
        return num(x, s["d"], True) + ("%p" if rate else s["u"] if s["u"] in ("배", "만 명", "만 건") else ""), x
    c, cv = chg(prev, True)
    yc, _ = chg(y, False)
    span = len(w) / (52 if wk else 4 if q else 12)
    top = below >= 50
    rk = max(1, round(100 - below if top else below))
    rank = f"{round(span)}년 중 {'상위' if top else '하위'} {rk}%" if span >= 2.5 else "—"
    # 화면에 보이는 자릿수로 달라지지 않았으면 방향도 같음으로 본다
    way = 0 if cv is None or not re.search(r"[1-9]", c) else 1 if cv > 0 else -1
    return {"id": s["id"], "label": s["n"], "now": val(s, now), "prev": "—" if prev is None else val(s, prev), "chg": c, "way": way, "y1": "—" if y is None else val(s, y), "y1_chg": yc,
            "rank": rank, "asof": _asof(s), "every": s["f"], "raw": {"now": now, "prev": prev, "y1": y}, "unit": s["u"], "d": s["d"]}


def _asof(s: dict) -> str:
    o = date.fromisoformat(s["obs"])
    return f"{o.year}년 {(o.month - 1) // 3 + 1}분기" if s["f"] == "분기" else f"{o.year}년 {o.month}월" if s["f"] == "월" else s["obs"]


def rows_of(ind: dict, amap: dict[str, Anchor]) -> dict[str, list[dict]]:
    by = {s["id"]: s for s in ind["series"]}
    out = {k: [row(by[i]) for i in ids if i in by] for k, (_, ids) in SECTIONS.items()}
    p = amap.get("payrolls_chg")
    if p is not None and p.value is not None:
        out["growth"].insert(0, _plain(p, "일자리 증감(최근 한 달)", f"{int(p.obs_date[:4])}년 {int(p.obs_date[5:7])}월"))
    out["earnings"] += [_plain(amap[i], lab, amap[i].obs_date) for i, lab in EARN if i in amap and amap[i].value is not None]
    return out


def _plain(a: Anchor, label: str, asof: str) -> dict:
    return {"id": a.anchor_id, "label": label, "now": a.display, "prev": "—", "chg": "—", "way": 0, "y1": "—", "y1_chg": "—", "rank": "—", "asof": asof, "every": "", "raw": None, "unit": a.unit, "d": a.decimals}


def rows_text(rows: dict[str, list[dict]]) -> str:
    out = []
    for k, (title, _) in SECTIONS.items():
        out += [f"### {title}", "지표 | 최신 | 직전(주간 자료는 1주 전, 월간은 한 달 전) | 직전 대비 | 1년 전 | 1년 변화 | 10년 중 위치 | 기준"]
        out += [" | ".join((r["label"], r["now"], r["prev"], r["chg"], r["y1"], r["y1_chg"], r["rank"], r["asof"])) for r in rows[k]]
    return "\n".join(out)


def _anchors(rows: dict[str, list[dict]], asof: str) -> list[Anchor]:
    """표에 보이는 모든 값을 숫자 대조에 쓸 수 있게 앵커로 바꾼다."""
    out = []

    def add(aid: str, label: str, shown: str, when: str) -> None:
        m = re.match(r"([+−]?)\$?([\d,]+(?:\.\d+)?)(.*)", shown)
        if not m:
            return
        body = m.group(2).replace(",", "")
        unit = m.group(3).strip()
        v = float(body) * (-1 if m.group(1) == MINUS else 1)
        k = {"만": 1e4, "천": 1e3}.get(unit[:1], 1.0)
        v, unit = v * k, unit if k == 1 else unit[1:].strip()
        out.append(Anchor(anchor_id=aid, series_key=aid, fred_id="", label_ko=label, value=v, unit=unit, decimals=len(body.partition(".")[2]) if k == 1 else 0, display=shown, obs_date=when, fetched_at_utc=None,
                          source_url="", frequency="weekly", freshness="fresh", derived=True, released_at=when))
    for rs in rows.values():
        for r in rs:
            for k, lab in (("now", ""), ("prev", " 직전"), ("chg", " 직전 대비"), ("y1", " 1년 전"), ("y1_chg", " 1년 변화")):
                add(f"r_{r['id']}_{k}", r["label"] + lab, r[k], asof)
            m = re.search(r"(\d+)년 중 (?:상위|하위) (\d+)%", r["rank"])
            if m:
                add(f"r_{r['id']}_rank", r["label"] + " 위치", m.group(2) + "%", asof)
    return out


# ------------------------------------------------------------------ 코드 문장(AI가 없거나 실패했을 때)
def _batchim(w: str) -> bool:
    ch = re.sub(r"\(.*?\)|[^\w가-힣]", "", w)[-1:] or "가"
    return (ord(ch) - 0xAC00) % 28 > 0 if "가" <= ch <= "힣" else ch in "013678LMNRlmnr"


def _say(r: dict) -> str:
    j = "은" if _batchim(r["label"]) else "는"
    if r["chg"] == "—" or r["way"] == 0:
        return f"{r['label']}{j} {r['now']}입니다."
    ref = "한 주 전보다" if r["every"] == "주" else "직전 분기보다" if r["every"] == "분기" else "한 달 전보다"
    return f"{r['label']}{j} {r['now']}{'으로' if r['now'][-1] in '명건' else '로'} {ref} {r['chg'].lstrip('+' + MINUS)} {'올랐습니다' if r['way'] > 0 else '내렸습니다'}."


def code_text(rows: dict[str, list[dict]]) -> dict[str, Any]:
    by = {r["id"]: r for rs in rows.values() for r in rs}
    sp, t = by["sp500"], by["ust10y"]
    way = lambda r, up, dn, same: up if r["way"] > 0 else dn if r["way"] < 0 else same  # noqa: E731
    sect = {f"{k}_ko": " ".join(_say(r) for r in rs[:3]) for k, rs in rows.items()}
    head = (f"주가와 10년 금리가 함께 {way(sp, '올랐습니다', '내렸습니다', '그대로입니다')}" if sp["way"] == t["way"] else
            f"주가는 {way(sp, '오르고', '내리고', '그대로이고')} 10년 금리는 {way(t, '올랐습니다', '내렸습니다', '그대로입니다')}")
    return {"headline_ko": head, "lead_ko": f"{_say(sp)} {_say(t)}",
            "points_ko": [_say(sp), _say(by["core_pce"]), _say(by["unrate"])], **sect}


def opinion_problems(p: WeeklyText) -> list[str]:
    return [f"{path}: 의견 표현 '{m.group(0)}'을 빼고 사실만 써라" for path, t in iter_text_fields(p) if (m := OPINION_RE.search(t))] + \
           ([f"headline_ko: {len(p.headline_ko)}자다. 40자 안으로 줄여라"] if len(p.headline_ko) > 46 else [])


# ------------------------------------------------------------------ 실행
def list_reports(folder: Path = DIR) -> list[str]:
    return sorted(p.stem for p in folder.glob("20*.json"))


def load(run_date: str, folder: Path = DIR) -> dict | None:
    return read_json(folder / f"{run_date}.json")


def run(run_date: str, backend_name: str, folder: Path = DIR, backend: Any = None, fetcher=None, ind_path: Path = indicators.PATH,
        earnings_kw: dict | None = None, db_path: Path | None = None) -> dict:
    started, asof = now_utc(), date.fromisoformat(run_date)
    backend = backend if backend is not None else get_backend(backend_name)
    db = db_path or ROOT / settings()["paths"]["db_path"]
    anchors, _ = build_anchors(asof, fetcher)
    anchors, earn = add_earnings_anchors(anchors, asof, db, **(earnings_kw or {}))
    cal = calmod.load()
    anchors = annotate_released(anchors, cal)
    ind = indicators.refresh(asof, fetcher, db, ind_path)
    rows = rows_of(ind, {a.anchor_id: a for a in anchors})
    ctx = Ctx(run_date=run_date, backend_name=backend_name, backend=backend, anchors=anchors, agents=agent_ids(), models=dict(settings()["models"]))
    if ind["failed"]:
        ctx.warn(f"받지 못해 지난 값을 쓴 지표: {', '.join(ind['failed'])}")
    brief: dict = {"status": "disabled", "events": []}
    text, ai = code_text(rows), False
    if backend is not None:
        try:
            brief, _u = make_brief(backend, run_date, anchors, ctx.models["brief"])
            brief["moves"], _u = explain_moves(backend, run_date, anchors, ctx.models["brief"], BRIEF_TOOLS)
        except AuthError:
            raise
        except Exception as e:  # noqa: BLE001 - 뉴스는 배경 자료다
            ctx.warn(f"뉴스 정리 실패: {str(e)[:150]}")
        table = ctx.table
        ctx.anchors = anchors + _anchors(rows, ind["end"])
        ctx.timing = TimingContext.build(asof, ctx.anchors, cal, brief)
        user = render("weekly_report", run_date=run_date, rows_text=rows_text(rows), anchors_table=table, brief_text=brief_text(brief))
        for model in dict.fromkeys((ctx.models["cio"], ctx.models["fallback"])):
            p, info = validated_call(ctx, "weekly_report", "", "너는 주간 시장 보고서의 편집자다. 사실만 쉬운 한국어로 전한다. 지정된 JSON 하나만 출력한다.", user, WeeklyText, model,
                                     meta={"anchors": anchors, "rows": rows}, semantic=opinion_problems)
            if p is None:
                continue
            code, text, ai = text, p.model_dump(), True
            bad = {v["path"].split("[")[0] for v in info["final_violations"]} | {x.split(":")[0].split("[")[0] for x in info["semantic_problems"]}
            for k in bad & set(code):                 # 끝까지 대조되지 않은 칸은 코드 문장으로 바꾼다
                text[k] = code[k]
            if bad:
                ctx.warn(f"대조되지 않아 코드 문장으로 바꾼 칸: {', '.join(sorted(bad))}")
            break
    doc = {"run_date": run_date, "backend": backend_name, "status": "ok" if ai else "data_only" if backend is None else "partial", "started_at_utc": started, "finished_at_utc": now_utc(),
           "commit_sha": commit_sha(), "ai": ai, "data_end": ind["end"], "text": text, "rows": rows, "brief": brief, "events": calmod.with_prior_values(calmod.upcoming(asof, cal, 10), anchors),
           "chart": indicators.cut(ind, ("main", "inflation", "jobs", "credit")), "earnings_status": earn["status"], "anchors": anchors, "warnings": ctx.warnings, "usage": ctx.usage, "validation": ctx.numbers}
    write_json(folder / f"{run_date}.json", doc)
    return doc


def report_text(doc: dict) -> str:
    """위원들이 읽는 보고서 전문."""
    t = doc["text"]
    out = [f"제목: {t['headline_ko']}", t["lead_ko"], *(f"- {p}" for p in t["points_ko"])]
    for k, (title, _) in SECTIONS.items():
        out += [f"\n## {title}", t[f"{k}_ko"]]
        out += [f"- {r['label']}: {r['now']}" + (f", 직전 대비 {r['chg']}" if r["chg"] != "—" else "") + (f", 1년 전 {r['y1']}" if r["y1"] != "—" else "") + (f", {r['rank']}" if r["rank"] != "—" else "") + f" ({r['asof']})"
                for r in doc["rows"][k]]
    out += ["\n## 최근 사건", brief_text(doc["brief"])]
    if doc["events"]:
        out += ["\n## 다가오는 발표", *(f"- {e['date_et']} {e['event_ko']}" for e in doc["events"])]
    return "\n".join(out)


def thresholds(doc: dict) -> list[dict]:
    """보고서에 나온 숫자는 위원도 인용할 수 있다(숫자 대조용)."""
    return [{"threshold": a.value, "anchor_id": a.anchor_id} for a in _anchors(doc["rows"], doc["data_end"])]
