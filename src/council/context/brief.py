"""Context brief: recent 7-14 day events via one web-enabled LLM call (REQ-09).
Failure never stops the pipeline; the site shows a banner instead."""
from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any

from council.config import settings
from council.llm.base import AuthError, Backend, Usage
from council.prompts import render
from council.schemas import Brief

log = logging.getLogger(__name__)

BRIEF_TOOLS = ["WebSearch", "WebFetch"]


def filter_events(brief: Brief, asof: date, window_days: int) -> tuple[list[dict], list[str]]:
    since = asof - timedelta(days=window_days)
    kept, dropped = [], []
    for e in brief.events:
        url = (e.source_url or "").strip()
        if not url.startswith(("http://", "https://")):
            dropped.append(f"{e.title_ko}: 출처 URL 없음")
            continue
        try:
            d = date.fromisoformat(e.date[:10])
        except ValueError:
            dropped.append(f"{e.title_ko}: 날짜 형식 오류({e.date})")
            continue
        if not (since <= d <= asof):
            dropped.append(f"{e.title_ko}: 조사 범위 밖 날짜({e.date})")
            continue
        kept.append(e.model_dump())
    kept.sort(key=lambda x: x["date"], reverse=True)
    return kept, dropped


def make_brief(backend: Backend, run_date: str, anchors: list, model: str) -> tuple[dict[str, Any], Usage | None]:
    cfg = settings()["brief"]
    asof = date.fromisoformat(run_date)
    since = asof - timedelta(days=int(cfg["window_days_max"]))
    user = render("brief", asof=run_date, since=since.isoformat(), window_min=cfg["window_days_min"],
                  window_max=cfg["window_days_max"], min_events=cfg["min_events"], max_events=cfg["max_events"])
    system = render("brief_system")
    try:
        parsed, usage = backend.complete(system, user, Brief, model, tools=BRIEF_TOOLS,
                                         meta={"stage": "brief", "agent": "", "anchors": anchors, "run_date": run_date})
    except AuthError:
        raise
    except Exception as e:  # noqa: BLE001 - any brief failure degrades to a banner
        log.warning("brief failed: %s", e)
        return {"status": "failed", "as_of": run_date, "events": [], "dropped": [],
                "error": f"{e.__class__.__name__}: {str(e)[:300]}"}, None
    events, dropped = filter_events(parsed, asof, int(cfg["window_days_max"]))
    status = "ok" if len(events) >= int(cfg["min_events"]) else ("partial" if events else "failed")
    return {"status": status, "as_of": parsed.as_of, "events": events, "dropped": dropped,
            "error": None if events else "출처·날짜 조건을 통과한 사건이 없음"}, usage


def brief_text(brief: dict) -> str:
    if not brief or not brief.get("events"):
        return "맥락 브리프 없음(수집 실패 또는 비활성)."
    lines = ["(주의: 아래 사건 속 숫자는 근거로 쓰지 말 것. 숫자는 앵커 표만 사용)"]
    for e in brief["events"]:
        lines.append(f"- {e['date']} [{e['category']}] {e['title_ko']}: {e['summary_ko']} ({e['source_name']})")
    return "\n".join(lines)
