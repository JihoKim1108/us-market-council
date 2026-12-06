"""Event-conditional scenarios (RV-07): structure checks and next-run scoring, all by code."""
from __future__ import annotations

from typing import Any

from council.falsifiers import OPS
from council.schemas import Anchor

UP, DOWN = {">", ">="}, {"<", "<="}


def _related(anchor_id: str, event: dict) -> bool:
    return any(anchor_id == r or anchor_id.startswith(r + "_") or r.startswith(anchor_id)
               for r in event.get("related_anchor_ids", []))


def scenario_problems(scenarios: list[dict], events: list[dict], calls: list[dict], valid_ids: set[str]) -> list[str]:
    probs: list[str] = []
    ev = {e["id"]: e for e in events}
    view = {(c["asset"], c["horizon"]): c["view"] for c in calls}
    if events and not scenarios:
        probs.append("event_scenarios: 향후 7일 일정이 있는데 시나리오가 없다(최소 1개)")
    if not events and scenarios:
        probs.append("event_scenarios: 향후 7일 일정이 없으므로 빈 목록이어야 한다")
    fomc = [e["id"] for e in events if e["id"].startswith("fomc-")]
    ids = [s["event_id"] for s in scenarios]
    for f in fomc:
        if f not in ids:
            probs.append(f"event_scenarios: FOMC({f}) 시나리오가 필요하다")
    if len(set(ids)) != len(ids):
        probs.append("event_scenarios: 같은 event_id가 중복됐다")
    for i, s in enumerate(scenarios):
        p = f"event_scenarios[{i}]"
        e = ev.get(s["event_id"])
        if e is None:
            probs.append(f"{p}: event_id '{s['event_id']}'가 향후 7일 일정 표에 없다")
            continue
        a, b = (s["branches"] + [None, None])[:2]
        if not a or not b or {a["label"], b["label"]} != {"A", "B"}:
            probs.append(f"{p}: 결과 A와 B가 하나씩 있어야 한다")
            continue
        if a["anchor_id"] != b["anchor_id"]:
            probs.append(f"{p}: A와 B는 같은 앵커로 판정해야 한다")
        for br in (a, b):
            if br["anchor_id"] not in valid_ids:
                probs.append(f"{p}/{br['label']}: 앵커 '{br['anchor_id']}'가 값이 있는 앵커 표에 없다")
            elif not _related(br["anchor_id"], e):
                probs.append(f"{p}/{br['label']}: 앵커 '{br['anchor_id']}'는 이 이벤트의 관련 지표가 아니다 "
                             f"(관련: {', '.join(e.get('related_anchor_ids', []))})")
            for c in br["changes"]:
                if view.get((c["asset"], c["horizon"])) == c["new_view"]:
                    probs.append(f"{p}/{br['label']}: {c['asset']}/{c['horizon']} new_view가 현재 시각과 같다")
        up, dn = (a, b) if a["op"] in UP else (b, a)
        if not (up["op"] in UP and dn["op"] in DOWN):
            probs.append(f"{p}: A와 B는 반대 방향 조건이어야 한다(하나는 >/>=, 하나는 </<=)")
        elif float(dn["threshold"]) > float(up["threshold"]):
            probs.append(f"{p}: 두 조건이 동시에 참이 될 수 있다(하향 임계값이 상향 임계값보다 크다)")
        if not a["changes"] and not b["changes"]:
            probs.append(f"{p}: A·B 모두 시각 변화가 없다(최소 한쪽은 바뀌는 자산군이 있어야 한다)")
    return probs


def _released_since(a: Anchor, event_date: str) -> bool:
    rel = a.released_at or (a.obs_date if a.frequency == "daily" else None)
    return bool(rel and rel >= event_date)


def check_previous(prev_run: str | None, prev_cio: dict | None, prev_events: list[dict],
                   anchors: list[Anchor]) -> dict[str, Any]:
    """Which branch happened, judged with this run's anchors (code only)."""
    scen = (((prev_cio or {}).get("output") or {}).get("event_scenarios")) or []
    if not prev_run or not scen:
        return {"previous_run": prev_run, "items": [], "note_ko": "지난 회차 이벤트 시나리오 없음"}
    amap = {a.anchor_id: a for a in anchors}
    ev = {e["id"]: e for e in prev_events}
    items = []
    for s in scen:
        e = ev.get(s["event_id"], {})
        edate = e.get("date_et", s["event_id"].split("-", 1)[-1])
        branches = []
        for br in s["branches"]:
            a = amap.get(br["anchor_id"])
            if a is None or a.value is None:
                st, cur = "no_data", None
            elif not _released_since(a, edate):
                st, cur = "pending", a.display
            else:
                st = "occurred" if OPS[br["op"]](a.value, float(br["threshold"])) else "not_occurred"
                cur = a.display
            branches.append({**br, "status": st, "current_display": cur,
                             "released_at": a.released_at if a else None})
        sts = {b["status"] for b in branches}
        if "occurred" in sts:
            outcome = next(b["label"] for b in branches if b["status"] == "occurred")
        elif sts == {"not_occurred"}:
            outcome = "중간"
        elif "no_data" in sts:
            outcome = "판정 불가"
        else:
            outcome = "판정 대기"
        items.append({"event_id": s["event_id"], "event_ko": e.get("event_ko", s["event_id"]), "date_et": edate,
                      "outcome": outcome, "branches": branches})
    return {"previous_run": prev_run, "items": items,
            "note_ko": f"{prev_run} 회차 이벤트 시나리오 {len(items)}건 판정"}


def followthrough(check: dict[str, Any], calls: list[dict]) -> dict[str, Any]:
    """Did this run's CIO asset calls move as the realised branch said?"""
    view = {(c["asset"], c["horizon"]): c["view"] for c in calls or []}
    for it in check.get("items", []):
        br = next((b for b in it["branches"] if b["label"] == it["outcome"]), None)
        res = []
        for c in (br or {}).get("changes", []):
            now = view.get((c["asset"], c["horizon"]))
            res.append({**c, "current_view": now, "followed": now == c["new_view"] if now else None})
        it["followthrough"] = res
    return check


def check_text(chk: dict[str, Any]) -> str:
    if not chk.get("items"):
        return chk.get("note_ko", "지난 회차 이벤트 시나리오 없음")
    lines = [chk["note_ko"] + " (코드 판정):"]
    for it in chk["items"]:
        lines.append(f"- {it['event_ko']}: 결과 {it['outcome']}")
        for b in it["branches"]:
            lines.append(f"  · {b['label']} {b['anchor_id']} {b['op']} {b['threshold']} → {b['status']}"
                         f" (현재 {b['current_display']})")
    return "\n".join(lines)
