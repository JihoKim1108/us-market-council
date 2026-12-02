"""Machine-readable falsifier / watchlist checks against new anchor values (REQ-08)."""
from __future__ import annotations

import operator
from typing import Any

from council.schemas import Anchor

OPS = {">": operator.gt, "<": operator.lt, ">=": operator.ge, "<=": operator.le}


def evaluate(item: dict, anchors: dict[str, Anchor]) -> dict[str, Any]:
    a = anchors.get(item["anchor_id"])
    out = dict(item)
    if a is None or a.value is None:
        out.update(status="no_data", current_value=None, current_display=a.display if a else "앵커 없음",
                   distance=None)
        return out
    hit = OPS[item["op"]](a.value, float(item["threshold"]))
    out.update(status="triggered" if hit else "not_triggered", current_value=a.value,
               current_display=a.display, obs_date=a.obs_date,
               distance=round(float(item["threshold"]) - a.value, 6))
    return out


def collect_previous(r3: dict | None, cio: dict | None) -> list[dict]:
    """Falsifiers from the previous run: each agent's final R3 falsifiers + CIO watchlist."""
    items: list[dict] = []
    for agent, out in ((r3 or {}).get("outputs") or {}).items():
        for f in out.get("falsifiers", []):
            items.append({"owner": agent, "kind": "falsifier", **{k: f[k] for k in
                          ("anchor_id", "op", "threshold", "horizon_weeks", "meaning_ko")}})
        for v in out.get("asset_views", []) or []:
            f = v.get("falsifier")
            if f:
                items.append({"owner": agent, "kind": "asset", "anchor_id": f["anchor_id"], "op": f["op"],
                              "threshold": f["threshold"], "horizon_weeks": f.get("horizon_weeks"),
                              "meaning_ko": f.get("meaning_ko", ""), "asset": v["asset"], "horizon": v["horizon"],
                              "view": v["view"]})
    for w in (((cio or {}).get("output") or {}).get("watchlist") or []):
        items.append({"owner": "cio", "kind": "watchlist", "anchor_id": w["anchor_id"], "op": w["op"],
                      "threshold": w["threshold"], "horizon_weeks": None, "meaning_ko": w.get("why_ko", ""),
                      "title_ko": w.get("title_ko", "")})
    return items


def check(previous_run: str | None, prev_r3: dict | None, prev_cio: dict | None,
          anchors: list[Anchor]) -> dict[str, Any]:
    if previous_run is None:
        return {"previous_run": None, "items": [], "summary": {"triggered": 0, "not_triggered": 0, "no_data": 0},
                "note_ko": "이전 회차 없음"}
    amap = {a.anchor_id: a for a in anchors}
    items = [evaluate(i, amap) for i in collect_previous(prev_r3, prev_cio)]
    summary = {s: sum(1 for i in items if i["status"] == s) for s in ("triggered", "not_triggered", "no_data")}
    return {"previous_run": previous_run, "items": items, "summary": summary,
            "note_ko": f"{previous_run} 회차 조건 {len(items)}건 점검"}


def check_text(fc: dict) -> str:
    if not fc.get("previous_run"):
        return "이전 회차 없음"
    lines = [f"{fc['previous_run']} 회차 반증 조건 점검 (코드 판정):"]
    for i in fc["items"]:
        lines.append(f"- [{i['status']}] {i['owner']}: {i['anchor_id']} {i['op']} {i['threshold']} "
                     f"(현재 {i.get('current_display')}) — {i.get('meaning_ko', '')}")
    return "\n".join(lines)
