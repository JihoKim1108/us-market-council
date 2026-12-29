"""주간 보고서, 경제지표, 위원회 해석 화면의 뷰 모델."""
from __future__ import annotations

from pathlib import Path

from council.config import agent_ids
from council.store import read_json
from council.weekly import indicators, report, views

TONE_CLS = {"긍정": "stance-up", "중립": "stance-neutral", "경계": "stance-down"}
CHARTS = {"rates": "inflation", "growth": "jobs", "credit": "credit"}
REPORT_IDS = ["site-header", "report-head", "sec-main", "sec-rates", "sec-growth", "sec-earnings", "sec-credit", "site-footer", "disclaimer"]


def load(reports: Path = report.DIR, vdir: Path = views.DIR, ind: Path = indicators.PATH) -> dict | None:
    dates = report.list_reports(reports)
    if not dates:
        return None
    vd = sorted(p.stem for p in vdir.glob("20*.json"))
    return {"docs": [report.load(d, reports) for d in dates], "views": {d: views.load(d, vdir) for d in vd}, "ind": read_json(ind)}


def report_vm(doc: dict) -> dict:
    t = doc["text"]
    by = {r["id"]: r for rs in doc["rows"].values() for r in rs}
    pick = [(i, lab) for i, lab in (("sp500", "S&P 500, 한 주"), ("ust10y", "10년 금리, 한 주"), ("core_pce", "근원 PCE 물가"), ("unrate", "실업률")) if i in by]
    head = [{"label": lab, "value": by[i]["chg"] if i in ("sp500", "ust10y") else by[i]["now"], "cls": ("up" if by[i]["way"] > 0 else "down" if by[i]["way"] < 0 else "flat") if i in ("sp500", "ust10y") else ""}
            for i, lab in pick]
    secs = [{"id": f"sec-{k}", "title": title, "text": t[f"{k}_ko"], "rows": doc["rows"][k], "chart": CHARTS.get(k)} for k, (title, _) in report.SECTIONS.items()]
    b = doc["brief"]
    return {"doc": doc, "t": t, "head": head, "secs": secs, "news": b.get("events") or [], "moves": [m for m in b.get("moves") or [] if m["found"]],
            "events": [{"when": e["when_ko"], "event": e["event_ko"], "prior": ", ".join(f"{p['label_ko']} {p['display']}" for p in e.get("prior", [])[:3]), "src": e["source_url"]} for e in doc["events"]],
            "xp": indicators.dump(doc["chart"]), "is_mock": doc["backend"] == "mock"}


def report_jump(v: dict) -> list[tuple[str, str]]:
    return [("report-head", "이번 주 요약"), ("sec-main", "주가와 금리"), *((s["id"], s["title"]) for s in v["secs"])] + ([("sec-news", "이번 주 사건")] if v["news"] else []) + \
           ([("sec-calendar", "다가오는 발표")] if v["events"] else [])


def views_vm(doc: dict | None) -> dict | None:
    if not doc or not doc["members"]:
        return None
    from council.fund.page import FRAME_KO, short
    n = doc["note"]
    ms = [{"id": i, "short": short(i), "frame": FRAME_KO.get(i, ""), **doc["members"][i], "cls": TONE_CLS[doc["members"][i]["tone"]]} for i in agent_ids() if i in doc["members"]]
    ms.sort(key=lambda m: list(TONE_CLS).index(m["tone"]))
    count = {k: sum(m["tone"] == k for m in ms) for k in TONE_CLS}
    names = lambda ids: ", ".join(short(i) for i in ids)  # noqa: E731
    return {"date": doc["run_date"], "members": ms, "count": ", ".join(f"{k} {c}명" for k, c in count.items() if c), "note": n, "is_mock": doc["backend"] == "mock",
            "side_a": names(n["side_a_agents"]) if n else "", "side_b": names(n["side_b_agents"]) if n else ""}


def history_vm(w: dict) -> list[dict]:
    return [{"date": d["run_date"], "title": d["text"]["headline_ko"], "council": ((w["views"].get(d["run_date"]) or {}).get("note") or {}).get("headline_ko", "")} for d in reversed(w["docs"])]


def latest_json(v: dict, url: str, published: str | None) -> dict:
    d = v["doc"]
    return {"title": "테스트 데이터(mock) — 공개용 아님" if v["is_mock"] else f"미국 주간 보고서: {v['t']['headline_ko']}", "headline": v["t"]["headline_ko"], "date": d["run_date"], "label": "미국 · 주간 보고서",
            "summary": v["t"]["lead_ko"], "url": url, "status": d["status"], "published": published,
            "facts": [{"label": h["label"], "value": {"up": "▲ ", "down": "▼ "}.get(h["cls"], "") + h["value"]} for h in v["head"][:2]], "change": None}
