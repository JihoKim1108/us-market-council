"""View models for the v2 page sections (RV-06/07/08/12/13): KPIs, key points, calendar & scenarios,
earnings & valuation. Everything comes from stored run files; nothing is computed by an LLM."""
from __future__ import annotations

from typing import Any

from council.numfmt import fmt_threshold
from council.site.charts import core_charts

OP_KO = {">": "초과", "<": "미만", ">=": "이상", "<=": "이하"}
EARN_IDS = ["fwd_eps", "fwd_eps_chg_4w_pct", "fwd_pe", "fwd_pe_5y_avg", "fwd_pe_10y_avg", "erp_proxy",
            "eps_growth_q", "eps_surprise_pos_pct", "guidance_neg", "guidance_pos"]
VIEW_STANCE = {"확대": "stance-up", "중립": "stance-neutral", "축소": "stance-down"}
FRESH_KO = {"fresh": "최신", "stale": "지연", "unavailable": "산출 불가"}


def chg(a: dict | None) -> dict | None:
    """Price-change chip: Korean colours with arrow and sign (class only; text keeps the sign)."""
    if not a or a.get("value") is None:
        return None
    v = a["value"]
    return {"cls": "up" if v > 0 else ("down" if v < 0 else "flat"), "text": a["display"]}


def kpis(amap: dict, glance: dict | None) -> list[dict]:
    out = []
    if glance:
        out.append({"label": "위원회 평균 점수(R3)", "value": f"{glance['mean']:+.2f}".replace("-", "−"),
                    "sub": glance.get("stance") or "", "chg": None, "src": "코드 집계 · −5~+5"})
    for aid, chg_id, src in (("sp500", "sp500_chg_1w_pct", "FRED SP500 · 1주"),
                             ("ust10y", "ust10y_chg_1w_bp", "FRED DGS10 · 1주"),
                             ("fwd_pe", None, "FactSet")):
        a = amap.get(aid)
        if not a or a.get("value") is None:
            continue
        sub = ""
        if aid == "fwd_pe" and amap.get("fwd_pe_10y_avg", {}).get("value") is not None:
            sub = f"10년 평균 {amap['fwd_pe_10y_avg']['display']}"
        out.append({"label": a["label_ko"].replace("S&P 500 선행 12개월 P/E", "S&P 500 선행 P/E"),
                    "value": a["display"], "sub": sub, "chg": chg(amap.get(chg_id)) if chg_id else None,
                    "src": f"{src} · 기준 {a.get('obs_date') or '-'}"})
    return out[:4]


def key_points(cio: dict | None, glance: dict | None, cal: list[dict], scen: list[dict]) -> list[str]:
    pts = []
    if cio:
        pts.append(cio["one_line_summary_ko"])
    if glance and glance.get("consensus"):
        pts.append(f"가장 넓은 합의: {glance['consensus']['title']}({glance['consensus']['n']}명).")
    if glance and glance.get("conflict"):
        c = glance["conflict"]
        pts.append(f"가장 큰 충돌: {c['title']}({', '.join(c['a'])} 대 {', '.join(c['b'])}).")
    if cal:
        names = ", ".join(f"{e['event_ko']}({e['when_ko']})" for e in cal[:3])
        tail = f" 이벤트별 시나리오 {len(scen)}개를 아래에 둔다." if scen else ""
        pts.append(f"다음 주 공식 일정: {names}.{tail}")
    return pts


def calendar_vm(run: dict, amap: dict, asset_labels: dict, hz_labels: dict) -> dict[str, Any]:
    calf = run.get("calendar") or {}
    events = calf.get("upcoming") or []
    cio = (run.get("cio") or {}).get("output") or {}
    calls = {(c["asset"], c["horizon"]): c["view"] for c in cio.get("asset_calls", []) or []}
    ev = {e["id"]: e for e in events}
    scen = []
    for s in cio.get("event_scenarios", []) or []:
        e = ev.get(s["event_id"], {"event_ko": s["event_id"], "when_ko": ""})
        branches = []
        for b in sorted(s["branches"], key=lambda x: x["label"]):
            a = amap.get(b["anchor_id"]) or {}
            branches.append({
                "label": b["label"], "anchor": a.get("label_ko", b["anchor_id"]), "op": OP_KO[b["op"]],
                "threshold": fmt_threshold(b["threshold"], a or None),
                "current": a.get("display", "앵커 없음"), "outcome": b["outcome_ko"],
                "changes": [{"asset": asset_labels.get(c["asset"], c["asset"]), "horizon": hz_labels.get(c["horizon"], c["horizon"]),
                             "before": calls.get((c["asset"], c["horizon"])), "after": c["new_view"],
                             "stance": VIEW_STANCE.get(c["new_view"], "stance-none")} for c in b["changes"]]})
        scen.append({"event": e["event_ko"], "when": e.get("when_ko", ""), "branches": branches})
    prev = run.get("scenario_check") or {}
    prev_items = []
    for it in prev.get("items", []) or []:
        fl = it.get("followthrough") or []
        prev_items.append({"event": it["event_ko"], "outcome": it["outcome"],
                           "branches": [{"label": b["label"], "anchor": (amap.get(b["anchor_id"]) or {}).get("label_ko", b["anchor_id"]),
                                         "op": OP_KO[b["op"]], "threshold": fmt_threshold(b["threshold"], amap.get(b["anchor_id"])),
                                         "status": b["status"],
                                         "current": b.get("current_display")} for b in it["branches"]],
                           "followed": [f for f in fl if f.get("followed") is not None]})
    return {"events": events, "scenarios": scen, "prev": prev_items, "prev_run": prev.get("previous_run"),
            "checked_on": calf.get("checked_on"), "last_date": calf.get("last_date"), "has_file": bool(calf)}


def earnings_vm(amap: dict, anchors_doc: dict) -> dict[str, Any]:
    rows = [amap[i] for i in EARN_IDS if i in amap]
    log = (anchors_doc or {}).get("earnings_log") or {}
    src = next((a for a in rows if a.get("obs_date")), None)
    return {"rows": rows, "has": any(a.get("value") is not None for a in rows), "log": log,
            "report_date": src["obs_date"] if src else None, "source_url": src["source_url"] if src else None,
            "fresh": FRESH_KO.get(src["freshness"]) if src else None}


def charts_html(run: dict) -> list[str]:
    return core_charts(run.get("charts") or None)
