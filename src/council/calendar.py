"""Official release calendar (B3, RV-06): load config/calendar.yaml, pick the next 7 days, warn on horizon.

Dates are kept in US Eastern time as published by the Fed/BLS/BEA; Korean time is computed here
with daylight saving time handled by zoneinfo."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

from council.config import resolve

ET = ZoneInfo("America/New_York")
KST = ZoneInfo("Asia/Seoul")
WD = "월화수목금토일"
HORIZON_WARN_DAYS = 60


def load(path: Path | None = None) -> dict[str, Any]:
    data = yaml.safe_load((path or resolve("config/calendar.yaml")).read_text(encoding="utf-8"))
    for e in data["events"]:
        d = date.fromisoformat(str(e["date_et"]))
        e["date_et"] = d.isoformat()
        if e.get("time_et"):
            hh, mm = str(e["time_et"]).split(":")
            k = datetime(d.year, d.month, d.day, int(hh), int(mm), tzinfo=ET).astimezone(KST)
            e["date_kst"], e["time_kst"] = k.date().isoformat(), k.strftime("%H:%M")
            e["when_ko"] = f"{k.month}/{k.day}({WD[k.weekday()]}) {k:%H:%M} KST"
        else:
            e["date_kst"], e["time_kst"] = None, None
            e["when_ko"] = f"미국 동부 {d.month}/{d.day}({WD[d.weekday()]}) · 발표 시각 미기재"
    return data


def upcoming(asof: date, cal: dict[str, Any], days: int = 7) -> list[dict[str, Any]]:
    """Events whose US-Eastern date falls in (asof, asof + days]."""
    lo, hi = asof.isoformat(), (asof + timedelta(days=days)).isoformat()
    return [e for e in cal["events"] if lo < e["date_et"] <= hi]


def with_prior_values(events: list[dict[str, Any]], anchors: list) -> list[dict[str, Any]]:
    """Attach the latest anchor value for each related indicator ("직전 값")."""
    amap = {a.anchor_id: a for a in anchors}
    out = []
    for e in events:
        prior = []
        for aid in e.get("related_anchor_ids", []):
            a = amap.get(aid)
            if a is not None and a.value is not None:
                prior.append({"anchor_id": aid, "label_ko": a.label_ko, "display": a.display, "obs_date": a.obs_date})
        out.append({**e, "prior": prior})
    return out


def horizon_warning(asof: date, cal: dict[str, Any]) -> str | None:
    last = max(e["date_et"] for e in cal["events"])
    left = (date.fromisoformat(last) - asof).days
    if left <= HORIZON_WARN_DAYS:
        return (f"일정 파일(config/calendar.yaml)의 마지막 날짜 {last}까지 {left}일 남음 — "
                "공식 기관 페이지에서 다음 일정을 확인해 추가해야 한다")
    return None


def prompt_text(events: list[dict[str, Any]]) -> str:
    if not events:
        return "향후 7일 공식 발표 일정: 없음"
    lines = ["event_id | 일시 | 이벤트 | 관련 앵커(직전 값)"]
    for e in events:
        pv = ", ".join(f"{p['anchor_id']}={p['display']}" for p in e.get("prior", [])) or "-"
        lines.append(f"{e['id']} | {e['when_ko']} | {e['event_ko']} | {pv}")
    return "\n".join(lines)
