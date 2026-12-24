"""큰 움직임 두 가지를 다룬다(D-032).

1. 이후 변동(2-7): 지표 관측일보다 뒤의 뉴스가 같은 지표의 큰 변동을 전하면 앵커에 표시한다.
   표시는 앵커 표를 통해 R1·R2·R3·CIO에 모두 들어가고, 그 앵커를 근거로 쓴 서술이 이후 변동을 언급하는지 검사한다.
2. 움직임의 이유(2-8): 1주 변화가 기준을 넘은 지표의 이유를 브리프 단계에서 따로 찾는다.
   출처가 확인되지 않으면 "뚜렷한 이유를 확인하지 못함"으로 둔다.
"""
from __future__ import annotations

import logging
import re
from datetime import date, timedelta
from functools import lru_cache
from typing import Any

from pydantic import BaseModel

from council.config import CONFIG_DIR, load_yaml
from council.llm.base import AuthError, Backend, Usage
from council.prompts import render
from council.schemas import Anchor, MoveReasons

log = logging.getLogger(__name__)
UNKNOWN_KO = "뚜렷한 이유를 확인하지 못함"
DOWN = r"급락|폭락|급반락|하락|떨어|내렸|내려|내린|밀렸|축소"
UP = r"급등|폭등|급반등|상승|올랐|올라|오른|뛰었|치솟|확대"
SHARP = re.compile(r"급락|폭락|급반락|급등|폭등|급반등|치솟")
WAY = re.compile(f"(?P<down>{DOWN})|(?P<up>{UP})")
PCT = re.compile(r"(\d+(?:\.\d+)?)\s*%(?!p)")
SENT = re.compile(r"(?:[^.!?。\n]|(?<=\d)\.(?=\d))+")
SPAN = 32     # 지표 이름 뒤 몇 글자 안에서 등락 표현을 찾는가


@lru_cache(maxsize=1)
def moves_cfg() -> dict[str, Any]:
    return load_yaml(CONFIG_DIR / "moves.yaml")


# ------------------------------------------------------------------ 1. 이후 변동
def big_move_in(text: str, topic: dict) -> str | None:
    """문장 안에서 이 지표의 큰 변동을 찾으면 방향('하락'/'상승')."""
    others = [w for t in moves_cfg()["topics"] if t is not topic for w in t["words"]]
    for s in SENT.findall(text):
        for m in re.finditer("|".join(topic["words"]), s):
            tail = s[m.end():m.end() + SPAN]
            cut = re.search("|".join(others), tail)       # 다른 지표 이야기가 시작되면 거기서 끊는다
            tail = tail[:cut.start()] if cut else tail
            way = WAY.search(tail)
            if not way:
                continue
            pct = PCT.search(tail[:way.start()])
            big = SHARP.search(way.group(0)) or (pct and topic.get("news_big") and float(pct.group(1)) >= topic["news_big"])
            if big:
                return "하락" if way.group("down") else "상승"
    return None


def later_moves(brief: dict | None, anchors: list[Anchor]) -> list[dict[str, Any]]:
    """지표의 마지막 관측일보다 뒤에 보도된 큰 변동(지표마다 가장 최근 것 하나)."""
    obs = {a.anchor_id: a.obs_date for a in anchors if a.value is not None and a.obs_date}
    news = list((brief or {}).get("events") or [])
    news += [{"date": m["date"], "title_ko": "", "summary_ko": m["reason_ko"], "source_url": m["source_url"],
              "source_name": m["source_name"]} for m in (brief or {}).get("moves") or [] if m["found"]]
    out = []
    for t in moves_cfg()["topics"]:
        base = obs.get(t["series_key"])
        if not base:
            continue
        for e in sorted(news, key=lambda x: x["date"], reverse=True):
            if e["date"][:10] <= base:
                break
            way = big_move_in(e["title_ko"], t) or big_move_in(e["summary_ko"], t)
            if way:
                out.append({"series_key": t["series_key"], "label_ko": t["label_ko"], "obs_date": base,
                            "event_date": e["date"][:10], "direction": way, "title_ko": e["title_ko"],
                            "source_url": e["source_url"], "source_name": e["source_name"]})
                break
    return out


def annotate_later(anchors: list[Anchor], moves: list[dict]) -> list[Anchor]:
    by = {m["series_key"]: m for m in moves}
    return [a if a.series_key not in by or a.value is None else a.model_copy(update={
        "later_ko": f"이후 변동 있음: 관측일 뒤인 {by[a.series_key]['event_date']}에 큰 폭 {by[a.series_key]['direction']} 보도"})
        for a in anchors]


LATER_RE = re.compile(r"(이후|그\s*뒤|뒤이어|다음\s*날|관측일\s*뒤|\d일)[^.!?。]{0,60}(" + DOWN + "|" + UP + r"|반등|반락|되돌|변동|움직)")


def later_sentence(ids: list[str], amap: dict[str, Anchor]) -> str:
    a = next(amap[i] for i in ids if i in amap and amap[i].later_ko)
    label = next((t["label_ko"] for t in moves_cfg()["topics"] if t["series_key"] == a.series_key), a.label_ko)
    d, way = re.search(r"(\d{4}-\d{2}-\d{2})에 큰 폭 (하락|상승)", a.later_ko).groups()
    return f"다만 이 값({a.obs_date} 관측) 이후 {d}에 {label}의 큰 폭 {way}이 보도됐다."


# 근거 앵커를 달고 있는 서술 필드: (목록, 앵커 필드, 서술 필드)
_USES = [("evidence", "anchor_id", "interpretation_ko"), ("asset_views", "evidence_anchor_ids", "rationale_ko"),
         ("rebuttals", "evidence_anchor_ids", "argument_ko")]


def _uses(data: dict, anchors: list[Anchor]):
    """이후 변동이 있는 앵커를 근거로 쓰는데 그 변동을 말하지 않은 곳: (담은 객체, 필드, 경로, 앵커들)."""
    amap = {a.anchor_id: a for a in anchors}
    flagged = {k for k, a in amap.items() if a.later_ko}
    if not flagged:
        return
    for name, idf, textf in _USES:
        for i, it in enumerate(data.get(name) or []):
            ids = it.get(idf)
            hit = [x for x in ([ids] if isinstance(ids, str) else ids or []) if x in flagged]
            if hit and not LATER_RE.search(it.get(textf, "")):
                yield it, textf, f"{name}[{i}].{textf}", hit
    # 앵커 id가 없는 서술(핵심 논지, CIO 결론 등)은 표시값을 그대로 인용한 경우만 본다
    for holder, key, path in _plain_fields(data):
        hit = [k for k in flagged if amap[k].display.lstrip("+−$") in holder[key]
               and re.search("|".join(w for t in moves_cfg()["topics"] if t["series_key"] == amap[k].series_key for w in t["words"]), holder[key])]
        if hit and not LATER_RE.search(holder[key]):
            yield holder, key, path, hit


def _plain_fields(data: dict):
    for k, v in data.items():
        if isinstance(v, str) and k.endswith("_ko") and k not in ("regime_label_ko", "stance_label_ko"):
            yield data, k, k
    for name in ("claims", "consensus", "conflicts", "asset_calls"):
        for i, it in enumerate(data.get(name) or []):
            for k in ("text_ko", "detail_ko", "rationale_ko"):
                if isinstance(it.get(k), str):
                    yield it, k, f"{name}[{i}].{k}"
    for name in ("horizon_views", "short_term", "mid_term"):
        for k, v in (data.get(name) or {}).items():
            if k in ("detail_ko", "short_1_4w_ko", "mid_3_12m_ko"):
                yield data[name], k, f"{name}.{k}"


def later_problems(obj: BaseModel, anchors: list[Anchor]) -> list[str]:
    return [f"{path}: 근거 앵커 {', '.join(hit)}에 '이후 변동 있음' 표시가 있다. 관측일 이후 큰 변동이 보도됐다는 점을 함께 써라(숫자 없이)"
            for _, _, path, hit in _uses(obj.model_dump(), anchors)]


def add_later_sentences(obj: BaseModel, anchors: list[Anchor]) -> tuple[BaseModel, list[dict]]:
    """재생성 뒤에도 빠져 있으면 코드가 만든 문장을 붙인다."""
    data, amap, done = obj.model_dump(), {a.anchor_id: a for a in anchors}, []
    for holder, key, path, hit in list(_uses(data, anchors)):
        s = later_sentence(hit, amap)
        holder[key] = holder[key].rstrip() + " " + s
        done.append({"path": path, "token": "이후 변동 언급 없음", "replacement": s})
    return type(obj).model_validate(data), done


# ------------------------------------------------------------------ 2. 움직임의 이유
def big_moves(anchors: list[Anchor]) -> list[dict[str, Any]]:
    """1주 변화가 기준을 넘은 지표."""
    amap = {a.anchor_id: a for a in anchors if a.value is not None}
    out = []
    for r in moves_cfg()["reasons"]:
        hit = [amap[i] for i in r["anchor_ids"] if i in amap and abs(amap[i].value) >= r["min_abs"]]
        if hit:
            out.append({"id": r["id"], "label_ko": r["label_ko"], "anchor_ids": [a.anchor_id for a in hit],
                        "display": ", ".join(f"{a.label_ko} {a.display}" for a in hit), "obs_date": max(a.obs_date for a in hit)})
    return out


def explain_moves(backend: Backend, run_date: str, anchors: list[Anchor], model: str,
                  tools: list[str]) -> tuple[list[dict[str, Any]], Usage | None]:
    """큰 움직임마다 출처가 있는 이유 하나. 실패하거나 출처가 없으면 '확인하지 못함'."""
    moves = big_moves(anchors)
    if not moves:
        return [], None
    asof = date.fromisoformat(run_date)
    got: dict[str, Any] = {}
    usage = None
    try:
        parsed, usage = backend.complete(render("brief_system"), render("brief_moves", asof=run_date, moves=moves), MoveReasons, model,
                                         tools=tools, meta={"stage": "brief_moves", "agent": "", "moves": moves, "run_date": run_date})
        got = {r.move_id: r for r in parsed.reasons}
    except AuthError:
        raise
    except Exception as e:  # noqa: BLE001 - 이유 조사가 실패해도 실행은 계속한다
        log.warning("move reasons failed: %s", e)
    out = []
    for m in moves:
        r = got.get(m["id"])
        why = _reject(r, date.fromisoformat(m["obs_date"]), asof)
        base = {**m, "found": why is None, "reason_ko": UNKNOWN_KO, "date": "", "source_url": "", "source_name": "", "rejected": why}
        out.append(base if why else {**base, "reason_ko": r.reason_ko.strip(), "date": r.date[:10],
                                     "source_url": r.source_url.strip(), "source_name": r.source_name.strip()})
    return out, usage


def _reject(r, obs: date, asof: date) -> str | None:
    if r is None or not r.found:
        return "이유를 찾지 못함"
    if not r.source_url.strip().startswith(("http://", "https://")) or not r.source_name.strip() or not r.reason_ko.strip():
        return "출처 없음"
    try:
        d = date.fromisoformat(r.date[:10])
    except ValueError:
        return "날짜 형식 오류"
    return None if obs - timedelta(days=9) <= d <= asof else "움직인 기간 밖의 기사"


def moves_text(moves: list[dict] | None) -> str:
    if not moves:
        return ""
    lines = ["(최근 1주 큰 움직임과 확인된 이유. '확인하지 못함'이면 이유를 지어내지 마라)"]
    for m in moves:
        src = f" ({m['date']}, {m['source_name']})" if m["found"] else ""
        lines.append(f"- {m['display']}: {m['reason_ko']}{src}")
    return "\n".join(lines)
