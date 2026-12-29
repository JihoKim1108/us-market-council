"""위원 7명이 같은 주간 보고서를 읽고 남기는 해석. 모의 비중은 바꾸지 않는다."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from council.config import ROOT, agent_ids, settings
from council.debate import Ctx, commit_sha, get_backend, now_utc, validated_call
from council.personas import all_cards, card_prompt_text
from council.prompts import render
from council.schemas import Anchor, WeeklyCouncil, WeeklyView
from council.store import read_json, write_json
from council.weekly import report

DIR = ROOT / "data" / "views"
MOCK_DIR = ROOT / "data" / "views_mock"


def load(run_date: str, folder: Path = DIR) -> dict | None:
    return read_json(folder / f"{run_date}.json")


def _council_problems(p: WeeklyCouncil, ids: set[str]) -> list[str]:
    a, b = set(p.side_a_agents), set(p.side_b_agents)
    out = [f"side_a_agents와 side_b_agents에 함께 들어간 위원: {', '.join(sorted(a & b))}"] if a & b else []
    return out + ([f"없는 위원 id: {', '.join(sorted((a | b) - ids))}"] if (a | b) - ids else [])


def run(run_date: str, backend_name: str, folder: Path = DIR, reports: Path = report.DIR, backend: Any = None) -> dict | None:
    """그날 보고서가 없거나 AI를 쓰지 않는 실행이면 아무것도 만들지 않는다."""
    doc = report.load(run_date, reports)
    backend = backend if backend is not None else get_backend(backend_name)
    if doc is None or backend is None:
        return None
    ids, cards, started = agent_ids(), all_cards(), now_utc()
    ctx = Ctx(run_date=run_date, backend_name=backend_name, backend=backend, anchors=[Anchor.model_validate(a) for a in doc["anchors"]], agents=ids, models=dict(settings()["models"]))
    text, thr = report.report_text(doc), report.thresholds(doc)
    older = [p.stem for p in sorted(folder.glob("20*.json")) if p.stem < run_date]
    prev = (load(older[-1], folder) or {}).get("members", {}) if older else {}

    def one(i: str):
        old = prev.get(i)
        p, _ = validated_call(ctx, "weekly_view", i, render("weekly_view_system", card=cards[i], card_text=card_prompt_text(cards[i])),
                              render("weekly_view", run_date=run_date, report_text=text, anchors_table=ctx.table,
                                     previous_text=f"{older[-1]} {old['tone']}: {old['read_ko']} {old['focus_ko']}" if old else "없음"),
                              WeeklyView, ctx.models["agent"], meta={"card": cards[i], "anchors": ctx.anchors}, extra_thresholds=thr, enums={"evidence_anchor_ids": ctx.anchor_ids})
        return i, p.model_dump() if p else None
    with ThreadPoolExecutor(max_workers=int(settings()["concurrency"])) as ex:
        got = {i: v for i, v in ex.map(one, ids) if v}
    note = None
    if len(got) >= 4:
        vt = "\n".join(f"[{i}] {cards[i]['label_ko']} ({v['tone']}): {v['read_ko']} {v['focus_ko']} 틀릴 수 있는 점: {v['worry_ko']}" for i, v in got.items())
        for model in dict.fromkeys((ctx.models["cio"], ctx.models["fallback"])):
            p, _ = validated_call(ctx, "weekly_council", "", "너는 투자위원회 기록을 쉽게 정리하는 편집자다. 투자 권유를 하지 않는다. 지정된 JSON 하나만 출력한다.",
                                  render("weekly_council", run_date=run_date, views_text=vt, anchors_table=ctx.table), WeeklyCouncil, model, meta={"anchors": ctx.anchors, "ids": list(got)},
                                  semantic=lambda q: _council_problems(q, set(got)), extra_thresholds=thr, enums={"side_a_agents": list(got), "side_b_agents": list(got)})
            if p and not _council_problems(p, set(got)):
                note = p.model_dump()
                break
    out = {"run_date": run_date, "backend": backend_name, "status": "ok" if len(got) == len(ids) and note else "partial", "started_at_utc": started, "finished_at_utc": now_utc(), "commit_sha": commit_sha(),
           "members": got, "note": note, "warnings": ctx.warnings, "usage": ctx.usage, "validation": ctx.numbers}
    if got:
        write_json(folder / f"{run_date}.json", out)
    return out
