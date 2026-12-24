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
    total: Usage | None = None
    events: list[dict] = []
    dropped: list[str] = []
    as_of = run_date
    attempts = int(cfg.get("max_attempts", 2))
    prompt = user
    last_error: str | None = None
    for attempt in range(attempts):
        try:
            parsed, usage = backend.complete(system, prompt, Brief, model, tools=BRIEF_TOOLS,
                                             meta={"stage": "brief", "agent": "", "anchors": anchors,
                                                   "run_date": run_date, "attempt": attempt})
        except AuthError:
            raise
        except Exception as e:  # noqa: BLE001 - any brief failure degrades to a banner
            log.warning("brief attempt %s failed: %s", attempt + 1, e)
            last_error = f"{e.__class__.__name__}: {str(e)[:300]}"
            continue
        if total is None:
            total = usage
        else:
            total.add(usage)
        kept, drop = filter_events(parsed, asof, int(cfg["window_days_max"]))
        dropped += drop
        seen = {(e["date"], e["title_ko"]) for e in events}
        events += [e for e in kept if (e["date"], e["title_ko"]) not in seen]
        as_of = parsed.as_of
        if len(events) >= int(cfg["min_events"]):
            break
        have = "\n".join(f"- {e['date']} {e['title_ko']}" for e in events) or "(없음)"
        prompt = (user + f"\n\n[보강 요청] 조건을 통과한 사건이 {len(events)}개뿐이다. 아래와 겹치지 않는 사건을 "
                  f"더 찾아 총 {cfg['min_events']}개 이상이 되게 하라. 범주(연준, 물가·고용, 재정·정치, 지정학, 에너지, "
                  f"기업 실적, AI 투자)를 고르게 살펴라.\n이미 확보:\n{have}")
    events = sorted(events, key=lambda x: x["date"], reverse=True)[: int(cfg["max_events"])]
    if not events:
        return {"status": "failed", "as_of": run_date, "events": [], "dropped": dropped,
                "error": last_error or "출처·날짜 조건을 통과한 사건이 없음"}, total
    status = "ok" if len(events) >= int(cfg["min_events"]) else "partial"
    return {"status": status, "as_of": as_of, "events": events, "dropped": dropped,
            "error": None if status == "ok" else f"사건 {len(events)}개(최소 {cfg['min_events']}개 미달)"}, total


def brief_text(brief: dict) -> str:
    from council.context.moves import moves_text
    why = moves_text((brief or {}).get("moves"))
    if not brief or not brief.get("events"):
        return "맥락 브리프 없음(수집 실패 또는 비활성)." + ("\n" + why if why else "")
    lines = ["(주의: 아래 사건 속 숫자는 근거로 쓰지 말 것. 숫자는 앵커 표만 사용)"]
    for e in brief["events"]:
        lines.append(f"- {e['date']} [{e['category']}] {e['title_ko']}: {e['summary_ko']} ({e['source_name']})")
    return "\n".join(lines + ([why] if why else []))
