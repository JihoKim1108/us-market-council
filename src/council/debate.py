"""Debate orchestration: anchors -> falsifier check -> brief -> R1 -> R2 -> R3 -> stats -> CIO (REQ-06)."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Callable

from pydantic import BaseModel

from council import falsifiers as fz
from council import stats as st
from council.config import ROOT, agent_ids, assets, paths_for, settings
from council.context import moves as mv
from council.context.brief import BRIEF_TOOLS, brief_text, make_brief
from council.data.anchors import anchors_table_text, build_anchors
from council.data.earnings import add_earnings_anchors
from council import calendar as calmod
from council import scenarios as scen
from council.timing import TimingContext, annotate_released, timing_violations
from council.llm.base import AuthError, Backend, LLMError, SchemaError, Usage
from council.personas import all_cards, card_prompt_text, registered_quotes
from council.prompts import render
from council.schemas import Anchor, CIOOutput, R1Output, R2Output, R3Output
from council.store import RunStore
from council.validate import (NumberValidator, anchor_id_problems, asset_call_problems, asset_view_problems,
                              conflict_problems, consensus_problems, enforce_quotes, guardrail_problems,
                              missing_data_violations, replace_unverified, response_problems, style_problems,
                              threshold_candidates)

log = logging.getLogger(__name__)


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def commit_sha() -> str:
    if os.environ.get("GITHUB_SHA"):
        return os.environ["GITHUB_SHA"]
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              timeout=10).stdout.strip() or "unknown"
    except OSError:
        return "unknown"


def get_backend(name: str) -> Backend | None:
    if name == "data_only":
        return None
    if name == "mock":
        from council.llm.mock import MockBackend
        return MockBackend()
    if name == "claude_cli":
        from council.llm.claude_cli import ClaudeCLIBackend
        return ClaudeCLIBackend()
    if name == "anthropic_api":
        from council.llm.anthropic_api import AnthropicAPIBackend
        return AnthropicAPIBackend()
    raise ValueError(f"unknown backend {name}")


@dataclass
class Ctx:
    run_date: str
    backend_name: str
    backend: Backend | None
    anchors: list[Anchor]
    agents: list[str]
    models: dict[str, str]
    warnings: list[str] = field(default_factory=list)
    usage: list[dict] = field(default_factory=list)
    numbers: dict[str, int] = field(default_factory=lambda: {"initial_violations": 0, "final_violations": 0,
                                                              "regenerations": 0, "quotes_removed": 0,
                                                              "schema_retries": 0})
    replacements: list[dict] = field(default_factory=list)   # RV-04 internal log (run_meta, Actions summary)
    events: list[dict] = field(default_factory=list)          # next-7-day official calendar (RV-06)
    timing: TimingContext | None = None                       # B1 timing checker context
    scenario_check: dict = field(default_factory=dict)        # previous run's event scenarios, judged (RV-07)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def warn(self, msg: str) -> None:
        log.warning(msg)
        with self.lock:
            self.warnings.append(msg)

    @property
    def anchor_ids(self) -> list[str]:
        return [a.anchor_id for a in self.anchors if a.value is not None]

    @property
    def table(self) -> str:
        return anchors_table_text(self.anchors)


def _record_usage(ctx: Ctx, stage: str, agent: str, model: str, usage: Usage | None, ok: bool) -> None:
    u = usage or Usage(model=model)
    with ctx.lock:
        n = sum(1 for x in ctx.usage if x["stage"] == stage and x["agent"] == agent)
        ctx.usage.append({"call_id": f"{stage}:{agent or '-'}:{n}", "stage": stage, "agent": agent,
                          "model": model, "model_reported": u.model, "input_tokens": u.input_tokens,
                          "output_tokens": u.output_tokens, "cache_read_tokens": u.cache_read_tokens,
                          "cache_creation_tokens": u.cache_creation_tokens, "cost_usd": u.cost_usd,
                          "duration_ms": u.duration_ms, "attempts": u.attempts, "ok": ok})
        if u.attempts > 1:
            ctx.numbers["schema_retries"] += u.attempts - 1


def validated_call(ctx: Ctx, stage: str, agent: str, system: str, user: str, schema: type[BaseModel],
                   model: str, meta: dict, semantic: Callable[[BaseModel], list[str]] | None = None,
                   extra_thresholds: list | None = None, tools: list[str] | None = None,
                   enums: dict[str, list[str]] | None = None) -> tuple[BaseModel | None, dict]:
    """LLM call + quote rule + numeric cross-check with up to N regenerations."""
    assert ctx.backend is not None
    regen_max = int(settings()["retries"]["number_regenerations"])
    base_nv = NumberValidator(ctx.anchors).with_thresholds(extra_thresholds or [])
    quotes = registered_quotes(agent) if agent in ctx.agents else registered_quotes()
    info: dict[str, Any] = {"regenerations": 0, "initial_violations": None, "final_violations": [],
                            "quotes_removed": [], "semantic_problems": []}
    prompt = user
    parsed: BaseModel | None = None
    for regen in range(regen_max + 1):
        try:
            parsed, usage = ctx.backend.complete(system, prompt, schema, model, tools=tools,
                                                 meta={**meta, "stage": stage, "agent": agent, "regen": regen},
                                                 enums=enums)
        except AuthError:
            _record_usage(ctx, stage, agent, model, None, False)
            raise
        except (SchemaError, LLMError) as e:
            _record_usage(ctx, stage, agent, model, None, False)
            ctx.warn(f"{stage}/{agent or 'cio'}: 호출 실패 — {str(e)[:200]}")
            info["error"] = str(e)[:500]
            return None, info
        _record_usage(ctx, stage, agent, model, usage, True)
        parsed, removed = enforce_quotes(parsed, quotes)
        info["quotes_removed"] += removed
        own_thresholds = []
        d = parsed.model_dump()
        own_thresholds += d.get("falsifiers", []) or []
        own_thresholds += d.get("watchlist", []) or []
        own_thresholds += [v["falsifier"] for v in d.get("asset_views", []) or [] if v.get("falsifier")]
        own_thresholds += [c["trigger"] for c in d.get("asset_calls", []) or []]
        own_thresholds += [b for sc in d.get("event_scenarios", []) or [] for b in sc.get("branches", [])]
        rep = base_nv.with_thresholds(own_thresholds).check(parsed)
        if ctx.timing is not None:
            rep.violations += timing_violations(parsed, ctx.timing)
        rep.violations += missing_data_violations(parsed, ctx.anchors)
        sem = (semantic(parsed) if semantic else []) + guardrail_problems(parsed) + style_problems(parsed)
        sem += mv.later_problems(parsed, ctx.anchors)
        if info["initial_violations"] is None:
            info["initial_violations"] = len(rep.violations)
        if rep.ok and not sem:
            info["final_violations"], info["semantic_problems"] = [], []
            break
        info["final_violations"] = [v.__dict__ for v in rep.violations]
        info["semantic_problems"] = sem
        if regen < regen_max:
            info["regenerations"] += 1
            fb = ["[검증 실패 — 아래 문제를 고쳐 다시 작성하라]"]
            fb += [(f"- 시점 오류 {v.token} (문장: {v.sentence}) — 날짜·'이번 주'는 앵커 표의 발표일과 맞춰라"
                    if v.token.startswith(("날짜 '", "'이번 주'", "'지난주'"))
                    else f"- 앵커 표에 값이 있는 지표를 없다고 썼다 {v.token} (문장: {v.sentence}) — 앵커 값을 인용하라"
                    if v.token.startswith("데이터 있음")
                    else f"- 앵커 표에 없는 수치 '{v.token}' (문장: {v.sentence})") for v in rep.violations]
            fb += [f"- {p}" for p in sem]
            fb.append("수치는 앵커 표의 표시값만 그대로 쓰고, 없으면 수치 없이 서술하라.")
            prompt = user + "\n\n" + "\n".join(fb)
    if parsed is not None and info["final_violations"]:
        from council.validate import Violation
        parsed, repl = replace_unverified(parsed, [Violation(**v) for v in info["final_violations"]], ctx.anchors)
        info["replaced"] = repl
        with ctx.lock:
            ctx.replacements += [{"stage": stage, "agent": agent or "cio", **r} for r in repl]
        ctx.warn(f"{stage}/{agent or 'cio'}: 재생성 후에도 앵커(수치·발표일)와 대조되지 않은 문장 {len(repl)}건 — 앵커 기반 대체 문장 적용")
    if parsed is not None and mv.later_problems(parsed, ctx.anchors):
        parsed, added = mv.add_later_sentences(parsed, ctx.anchors)
        info["semantic_problems"] = [p for p in info["semantic_problems"] if "이후 변동 있음" not in p]
        with ctx.lock:
            ctx.replacements += [{"stage": stage, "agent": agent or "cio", **r} for r in added]
    if info["semantic_problems"]:
        ctx.warn(f"{stage}/{agent or 'cio'}: 구조 검증 문제 {info['semantic_problems'][:3]}")
    with ctx.lock:
        ctx.numbers["initial_violations"] += info["initial_violations"] or 0
        ctx.numbers["final_violations"] += len(info["final_violations"])
        ctx.numbers["regenerations"] += info["regenerations"]
        ctx.numbers["quotes_removed"] += len(info["quotes_removed"])
    return parsed, info


# ------------------------------------------------------------------ text renderers
def r1_summary(agent: str, out: dict) -> str:
    claims = "; ".join(f"{c['claim_id']}: {c['text_ko']}" for c in out["claims"])
    return (f"[{agent}] 점수 {out['score']} ({out['stance_label_ko']}) — {out['core_thesis_ko']} | 주장: {claims}"
            f" | 자산군: {asset_views_brief(out.get('asset_views'))}")


def out_thresholds(out: dict) -> list[dict]:
    """Thresholds an output declared (falsifiers incl. per-asset ones); citable in later rounds."""
    return list(out.get("falsifiers", []) or []) + [v["falsifier"] for v in out.get("asset_views", []) or []
                                                    if v.get("falsifier")]


def asset_views_brief(views: list | None) -> str:
    if not views:
        return "없음"
    return ", ".join(f"{v['asset']}/{v['horizon']}={v['view']}" for v in views)


def assets_text() -> str:
    cfg = assets()
    lines = [f"- {a['id']} ({a['label_ko']}): {a['meaning_ko']}" for a in cfg["assets"]]
    lines.append("기간: " + ", ".join(f"{k} = {v['label_ko']}" for k, v in cfg["horizons"].items()))
    return "\n".join(lines)


def previous_text(prev_r1: dict | None, prev_r3: dict | None, agent: str) -> str:
    r3 = ((prev_r3 or {}).get("outputs") or {}).get(agent)
    r1 = ((prev_r1 or {}).get("outputs") or {}).get(agent)
    if not r3 and not r1:
        return "이전 회차 결론 없음"
    parts = []
    if r1:
        parts.append(f"지난 R1: {r1['core_thesis_ko']}")
    if r3:
        parts.append(f"지난 최종 점수 {r3['final_score']} — {r3['reason_ko']}")
        if r3.get("asset_views"):
            parts.append(f"지난 자산군 시각: {asset_views_brief(r3['asset_views'])}")
    return " / ".join(parts)


def scale_text() -> dict:
    return settings()["score_scale"]


def system_for(agent: str) -> str:
    card = all_cards()[agent]
    return render("agent_system", card=card, card_text=card_prompt_text(card), scale=scale_text(),
                  roster=[(a, all_cards()[a]["label_ko"]) for a in agent_ids()], assets_text=assets_text())


# ------------------------------------------------------------------ rounds
def run_r1(ctx: Ctx, brief: dict, fc: dict, prev_r1: dict | None, prev_r3: dict | None) -> tuple[dict, dict]:
    valid = set(ctx.anchor_ids)
    enums = {"anchor_id": ctx.anchor_ids, "evidence_anchor_ids": ctx.anchor_ids}

    def r1_sem(p: R1Output) -> list[str]:
        return anchor_id_problems(p, valid) + asset_view_problems([v.model_dump() for v in p.asset_views], valid)

    def one(agent: str):
        user = render("r1", run_date=ctx.run_date, anchors_table=ctx.table, brief_text=brief_text(brief),
                      falsifier_text=fz.check_text(fc), previous_text=previous_text(prev_r1, prev_r3, agent))
        return agent, validated_call(ctx, "r1", agent, system_for(agent), user, R1Output, ctx.models["agent"],
                                     meta={"card": all_cards()[agent], "anchors": ctx.anchors},
                                     semantic=r1_sem, enums=enums)

    outputs, checks = {}, {}
    with ThreadPoolExecutor(max_workers=int(settings()["concurrency"])) as ex:
        for agent, (parsed, info) in ex.map(one, ctx.agents):
            checks[agent] = info
            if parsed is not None:
                outputs[agent] = parsed.model_dump()
    return outputs, checks


def run_r2(ctx: Ctx, r1: dict) -> tuple[dict, dict, dict]:
    pairing = st.r2_pairs({a: r1[a]["score"] for a in r1}, ctx.agents)
    valid = set(ctx.anchor_ids)

    def one(agent: str):
        tgts = pairing["targets"][agent]
        tdata = [{"agent": t, "claims": r1[t]["claims"],
                  "evidence_anchor_ids": [e["anchor_id"] for e in r1[t]["evidence"]]} for t in tgts]
        ttext = "\n".join(f"### {t['agent']} (R1 점수 {r1[t['agent']]['score']})\n" +
                          "\n".join(f"- {c['claim_id']}: {c['text_ko']}" for c in t["claims"]) for t in tdata)
        if agent == pairing["median_agent"]:
            instr = (f"너는 중앙값 위원이다. 양 끝 진영({tgts[0]}, {tgts[-1]}) 각각에서 가장 약한 주장을 하나씩 골라 "
                     "총 2개를 반박하라.")
        else:
            instr = f"너와 짝지어진 위원은 {', '.join(tgts)}이다. 상대 주장 중 1~2개를 골라 반박하라."

        def sem(p: R2Output) -> list[str]:
            probs = anchor_id_problems(p, valid)
            for i, rb in enumerate(p.rebuttals):
                if rb.target_agent not in tgts:
                    probs.append(f"rebuttals[{i}].target_agent '{rb.target_agent}' 는 지정된 상대({tgts})가 아님")
                elif rb.target_claim_id not in {c["claim_id"] for c in r1[rb.target_agent]["claims"]}:
                    probs.append(f"rebuttals[{i}].target_claim_id '{rb.target_claim_id}' 가 상대 주장 목록에 없음")
            if agent == pairing["median_agent"] and len({rb.target_agent for rb in p.rebuttals}) < min(2, len(set(tgts))):
                probs.append("중앙값 위원은 양 끝 진영을 각각 1개씩 반박해야 함")
            return probs

        user = render("r2", run_date=ctx.run_date, anchors_table=ctx.table, own=r1[agent], targets_text=ttext,
                      instruction=instr)
        thr = [f for t in tgts for f in out_thresholds(r1[t])] + out_thresholds(r1[agent])
        return agent, validated_call(ctx, "r2", agent, system_for(agent), user, R2Output, ctx.models["agent"],
                                     meta={"card": all_cards()[agent], "anchors": ctx.anchors, "targets": tdata},
                                     semantic=sem, extra_thresholds=thr,
                                     enums={"evidence_anchor_ids": ctx.anchor_ids, "target_agent": tgts})

    outputs, checks = {}, {}
    agents = [a for a in ctx.agents if a in r1 and pairing["targets"].get(a)]
    with ThreadPoolExecutor(max_workers=int(settings()["concurrency"])) as ex:
        for agent, (parsed, info) in ex.map(one, agents):
            checks[agent] = info
            if parsed is not None:
                outputs[agent] = parsed.model_dump()
    return outputs, checks, pairing


def run_r3(ctx: Ctx, r1: dict, r2: dict) -> tuple[dict, dict]:
    valid = set(ctx.anchor_ids)
    present = [a for a in ctx.agents if a in r1]

    def one(agent: str):
        received = [(src, rb) for src, out in r2.items() for rb in out["rebuttals"] if rb["target_agent"] == agent]
        rtext = "\n".join(f"- from_agent={src}, claim_id={rb['target_claim_id']}: {rb['argument_ko']}"
                          for src, rb in received) or "받은 반박 없음"
        received_keys = [(src, rb["target_claim_id"]) for src, rb in received]
        others = "\n".join(r1_summary(a, r1[a]) for a in present if a != agent)
        user = render("r3", run_date=ctx.run_date, anchors_table=ctx.table,
                      own_r1=json.dumps(r1[agent], ensure_ascii=False, indent=1), rebuttals_text=rtext,
                      others_text=others, agent_ids=", ".join(a for a in present if a != agent))

        def sem(p: R3Output) -> list[str]:
            probs = anchor_id_problems(p, valid)
            ag = {x.agent for x in p.agrees_with}
            dg = {x.agent for x in p.disagrees_with}
            if ag & dg:
                probs.append(f"동시에 동의·불일치: {sorted(ag & dg)}")
            bad = (ag | dg) - (set(present) - {agent})
            if bad:
                probs.append(f"알 수 없거나 자기 자신인 에이전트: {sorted(bad)}")
            probs += response_problems([x.model_dump() for x in p.responses], received_keys)
            probs += asset_view_problems([v.model_dump() for v in p.asset_views], valid)
            return probs

        thr = out_thresholds(r1[agent]) + [f for src, _rb in received for f in out_thresholds(r1.get(src, {}))]
        return agent, validated_call(
            ctx, "r3", agent, system_for(agent), user, R3Output, ctx.models["agent"],
            meta={"card": all_cards()[agent], "anchors": ctx.anchors, "own_r1": r1[agent],
                  "r1_scores": {a: r1[a]["score"] for a in present}, "received": received_keys},
            semantic=sem, extra_thresholds=thr,
            enums={"anchor_id": ctx.anchor_ids, "evidence_anchor_ids": ctx.anchor_ids,
                   "from_agent": sorted({k[0] for k in received_keys}) or [agent],
                   "claim_id": sorted({k[1] for k in received_keys}) or ["c1"]})

    outputs, checks = {}, {}
    with ThreadPoolExecutor(max_workers=int(settings()["concurrency"])) as ex:
        for agent, (parsed, info) in ex.map(one, present):
            checks[agent] = info
            if parsed is not None:
                outputs[agent] = parsed.model_dump()
    return outputs, checks


def stats_text(s: dict) -> str:
    lines = [f"R1: 평균 {s['r1']['mean']}, 중앙값 {s['r1']['median']}, 표준편차 {s['r1']['stdev']}, "
             f"범위 {s['r1']['min']}~{s['r1']['max']}",
             f"R3: 평균 {s['r3']['mean']}, 중앙값 {s['r3']['median']}, 표준편차 {s['r3']['stdev']}, "
             f"범위 {s['r3']['min']}~{s['r3']['max']}",
             f"점수 변경 위원 수 {s['drift']['n_changed']}, 스탠스 라벨(규칙): {s['stance_label_ko']}",
             f"R3 점수: {s['r3_scores']}"]
    if s.get("agreement"):
        lines.append(f"가장 가까운 쌍: {s['agreement']['most_aligned']}, 가장 먼 쌍: {s['agreement']['most_opposed']}")
    return "\n".join(lines)


def asset_dist_text(dist: dict) -> str:
    """Code-computed distribution of the agents' final (R3) asset views, for the CIO."""
    if not dist:
        return "자산군 시각 없음"
    lines = []
    for a, hz in dist.items():
        for h, d in hz.items():
            c = d["counts"]
            lines.append(f"- {a}/{h}: 확대 {c['확대']} · 중립 {c['중립']} · 축소 {c['축소']} · 기권 {d['abstain']}"
                         f" → 다수 {d['plurality'] or '없음(동률 또는 참여 부족)'} | " +
                         ", ".join(f"{ag}={v}" for ag, v in d["by_agent"].items()))
    return "\n".join(lines)


def stats_numbers(s: dict) -> list[dict]:
    """Code-computed statistics become citable numbers for the CIO."""
    vals = []
    for rnd in ("r1", "r3"):
        for k in ("mean", "median", "stdev"):
            if s[rnd][k] is not None:
                vals.append({"threshold": s[rnd][k], "anchor_id": f"stats.{rnd}.{k}"})
    return vals


def run_cio(ctx: Ctx, brief: dict, fc: dict, r1: dict, r2: dict, r3: dict, s: dict) -> tuple[dict | None, dict]:
    present = set(r3)

    def sem(p: CIOOutput) -> list[str]:
        probs = anchor_id_problems(p, set(ctx.anchor_ids))
        for i, c in enumerate(p.consensus):
            probs += [f"consensus[{i}]: {x}" for x in consensus_problems(c.model_dump(), r3)]
        for i, c in enumerate(p.conflicts):
            probs += [f"conflicts[{i}]: {x}" for x in conflict_problems(c.model_dump(), present)]
        probs += asset_call_problems([c.model_dump() for c in p.asset_calls], s.get("assets") or {},
                                     set(ctx.anchor_ids))
        probs += scen.scenario_problems([x.model_dump() for x in p.event_scenarios], ctx.events,
                                        [c.model_dump() for c in p.asset_calls], set(ctx.anchor_ids))
        return probs

    user = render("cio", run_date=ctx.run_date, anchors_table=ctx.table, brief_text=brief_text(brief),
                  stats_text=stats_text(s), falsifier_text=fz.check_text(fc),
                  asset_dist_text=asset_dist_text(s.get("assets") or {}), assets_text=assets_text(),
                  r1_text="\n".join(r1_summary(a, r1[a]) for a in r1),
                  r2_text="\n".join(f"[{a}] → {rb['target_agent']}/{rb['target_claim_id']}: {rb['argument_ko']}"
                                    for a, o in r2.items() for rb in o["rebuttals"]),
                  r3_text="\n".join(
                      f"[{a}] 최종 {o['final_score']} (변경 {o['changed']}): {o['reason_ko']} | 동의 "
                      f"{[x['agent'] for x in o['agrees_with']]} | 불일치 {[x['agent'] for x in o['disagrees_with']]}"
                      for a, o in r3.items()),
                  agent_ids=", ".join(sorted(present)), events_text=calmod.prompt_text(ctx.events),
                  scenario_check_text=scen.check_text(ctx.scenario_check))
    thr = [f for o in r3.values() for f in out_thresholds(o)] + stats_numbers(s)
    meta = {"anchors": ctx.anchors, "r3": r3, "stats": s, "events": ctx.events}
    enums = {"anchor_id": ctx.anchor_ids, "supporting_agents": sorted(present), "side_a_agents": sorted(present),
             "side_b_agents": sorted(present), "event_id": [e["id"] for e in ctx.events] or ["none"]}
    model_used = ctx.models["cio"]
    parsed, info = validated_call(ctx, "cio", "", render("cio_system"), user, CIOOutput, model_used, meta,
                                  semantic=sem, extra_thresholds=thr, enums=enums)
    if parsed is None and ctx.models["fallback"] != ctx.models["cio"]:
        ctx.warn(f"CIO {ctx.models['cio']} 호출 실패 → {ctx.models['fallback']}로 대체")
        model_used = ctx.models["fallback"]
        parsed, info = validated_call(ctx, "cio", "", render("cio_system"), user, CIOOutput, model_used, meta,
                                      semantic=sem, extra_thresholds=thr, enums=enums)
    if parsed is None:
        return None, info
    out = parsed.model_dump()
    checks = {"consensus": [{"title_ko": c["title_ko"], "problems": consensus_problems(c, r3),
                             "verified": not consensus_problems(c, r3)} for c in out["consensus"]],
              "conflicts": [{"axis_title_ko": c["axis_title_ko"], "problems": conflict_problems(c, present),
                             "verified": not conflict_problems(c, present)} for c in out["conflicts"]],
              "numbers": info, "model_used": model_used}
    for c in checks["consensus"]:
        if not c["verified"]:
            ctx.warn(f"CIO 합의 '{c['title_ko']}' 코드 검증 실패: {c['problems']}")
    return {"output": out, "checks": checks}, info


# ------------------------------------------------------------------ main entry
def run(run_date: str, backend_name: str, backend: Backend | None = None,
        fetcher: Callable | None = None, store: RunStore | None = None,
        brief_enabled: bool | None = None, agents: list[str] | None = None,
        reuse_brief: bool = False, earnings_get: Callable | None = None,
        earnings_text: Callable | None = None) -> dict[str, Any]:
    started = now_utc()
    if store is None:
        p = paths_for(backend_name)
        store = RunStore(p["runs_dir"], p["db_path"])
    if backend is None and backend_name != "data_only":
        backend = get_backend(backend_name)
    cfg = settings()
    models = dict(cfg["models"])
    ctx_agents = agents or agent_ids()

    raw_series: dict = {}
    anchors, fetch_log = build_anchors(date.fromisoformat(run_date), fetcher, keep=raw_series)
    if earnings_get is None and fetcher is not None:
        earnings_get = lambda url: None  # noqa: E731  injected FRED data (tests): never hit the network
    ekw = {"text_of": earnings_text} if earnings_text else {}
    anchors, earn_log = add_earnings_anchors(anchors, date.fromisoformat(run_date), store.db_path,
                                             get=earnings_get, **ekw)
    cal = calmod.load()
    anchors = annotate_released(anchors, cal)
    asof = date.fromisoformat(run_date)
    ctx = Ctx(run_date=run_date, backend_name=backend_name, backend=backend, anchors=anchors,
              agents=ctx_agents, models=models)
    ctx.events = calmod.with_prior_values(calmod.upcoming(asof, cal), anchors)
    hw = calmod.horizon_warning(asof, cal)
    if hw:
        ctx.warn(hw)
    ctx.timing = TimingContext.build(asof, anchors, cal)
    for e in fetch_log:
        if e["status"] != "ok":
            ctx.warn(f"FRED {e['fred_id']} 수집 실패: {e.get('error', '')[:120]}")
    if earn_log["status"] != "ok":
        ctx.warn(f"{earn_log['source']} 수집 실패(저장 이력 사용): {earn_log.get('error', '')[:120]}")
    store.save(run_date, "anchors.json", {"anchors": anchors, "fetch_log": fetch_log, "earnings_log": earn_log})
    from council.chartdata import build as build_charts
    store.save(run_date, "charts.json", build_charts(raw_series, asof, store.db_path))
    store.save(run_date, "calendar.json", {"checked_on": cal.get("checked_on"), "upcoming": ctx.events,
                                           "horizon_warning": hw, "last_date": max(e["date_et"] for e in cal["events"])})

    prev = store.previous_run(run_date)
    prev_r1 = store.load(prev, "r1.json") if prev else None
    prev_r3 = store.load(prev, "r3.json") if prev else None
    prev_cio = store.load(prev, "cio.json") if prev else None
    fc = fz.check(prev, prev_r3, prev_cio, anchors)
    prev_cal = store.load(prev, "calendar.json") if prev else None
    ctx.scenario_check = scen.check_previous(prev, prev_cio, (prev_cal or {}).get("upcoming", []), anchors)
    store.save(run_date, "falsifier_check.json", fc)
    from council.scoring import score_all
    scorecard = score_all(store, run_date, raw_series)
    store.save(run_date, "scorecard.json", scorecard)

    brief: dict[str, Any] = {"status": "disabled", "events": [], "as_of": run_date, "error": None}
    r1: dict = {}
    r2: dict = {}
    r3: dict = {}
    cio: dict | None = None
    s: dict | None = None
    status = "ok"
    exit_code = 0
    r1c = r2c = r3c = {}
    pairing: dict = {}
    try:
        if backend is None:
            status = "data_only"
            brief = {"status": "disabled", "events": [], "as_of": run_date, "error": "에이전트 미실행(데이터 전용 모드)"}
        else:
            use_brief = cfg["brief"]["enabled"] if brief_enabled is None else brief_enabled
            saved_brief = store.load(run_date, "brief.json") if reuse_brief else None
            if saved_brief and saved_brief.get("status") == "ok":
                # 과거 기준일 재실행: 그날 만든 브리프를 그대로 써서 이후 사건이 섞이지 않게 한다.
                brief = saved_brief
                ctx.warn(f"맥락 브리프 재사용: {run_date}에 생성된 원본({len(brief.get('events', []))}건)")
            elif use_brief:
                brief, busage = make_brief(backend, run_date, anchors, models["brief"])
                _record_usage(ctx, "brief", "", models["brief"], busage, busage is not None)
                brief["moves"], musage = mv.explain_moves(backend, run_date, anchors, models["brief"], BRIEF_TOOLS)
                if brief["moves"]:
                    _record_usage(ctx, "brief_moves", "", models["brief"], musage, musage is not None)
                if brief["status"] != "ok":
                    ctx.warn(f"맥락 브리프 {brief['status']}: {brief.get('error')}")
            brief["later_moves"] = mv.later_moves(brief, anchors)
            store.save(run_date, "brief.json", brief)
            if brief["later_moves"]:
                anchors = ctx.anchors = mv.annotate_later(anchors, brief["later_moves"])
                store.save(run_date, "anchors.json", {"anchors": anchors, "fetch_log": fetch_log, "earnings_log": earn_log})
            ctx.timing = TimingContext.build(asof, anchors, cal, brief)

            r1, r1c = run_r1(ctx, brief, fc, prev_r1, prev_r3)
            store.save(run_date, "r1.json", {"outputs": r1, "checks": r1c})
            if len(r1) < 4:
                raise LLMError(f"R1 성공 에이전트 {len(r1)}명 — 토론 진행 불가")
            r2, r2c, pairing = run_r2(ctx, r1)
            store.save(run_date, "r2.json", {"pairing": pairing, "outputs": r2, "checks": r2c})
            r3, r3c = run_r3(ctx, r1, r2)
            store.save(run_date, "r3.json", {"outputs": r3, "checks": r3c})
            if len(r3) < 4:
                raise LLMError(f"R3 성공 에이전트 {len(r3)}명 — 종합 불가")
            s = st.compute_all(ctx_agents, r1, r3)
            store.save(run_date, "stats.json", s)
            cio, _ = run_cio(ctx, brief, fc, r1, r2, r3, s)
            if cio is None:
                raise LLMError("CIO 종합 실패")
            store.save(run_date, "cio.json", cio)
            scen.followthrough(ctx.scenario_check, cio["output"].get("asset_calls", []))
            missing = [a for a in ctx_agents if a not in r3]
            if missing:
                status = "partial"
                ctx.warn(f"일부 에이전트 결과 누락: {missing}")
    except AuthError as e:
        status, exit_code = "failed", 2
        ctx.warn(f"인증 실패로 즉시 중단: {str(e)[:200]}")
    except LLMError as e:
        status = "partial" if r1 else "failed"
        exit_code = 1
        ctx.warn(f"LLM 단계 실패: {str(e)[:200]}")
    if status == "partial":
        exit_code = 1
    if backend is not None and brief.get("status") not in ("ok", "disabled") and status == "ok":
        status = "ok_with_warnings"
    if backend is not None and status in ("ok", "ok_with_warnings") and ctx.numbers["final_violations"]:
        status = "ok_with_warnings"
    if not (store.run_dir(run_date) / "brief.json").exists():
        store.save(run_date, "brief.json", brief)
    for name, obj in (("r1.json", {"outputs": r1, "checks": r1c}),
                      ("r2.json", {"pairing": pairing, "outputs": r2, "checks": r2c}),
                      ("r3.json", {"outputs": r3, "checks": r3c})):
        if not (store.run_dir(run_date) / name).exists():
            store.save(run_date, name, obj)
    if s is None and r1:
        s = st.compute_all(ctx_agents, r1, r3) if r3 else {"r1": st.describe({a: r1[a]["score"] for a in r1})}
    store.save(run_date, "stats.json", s or {})
    if cio is None:
        store.save(run_date, "cio.json", {"output": None, "checks": None})

    totals = {
        "calls": len(ctx.usage),
        "input_tokens": sum(u["input_tokens"] for u in ctx.usage),
        "output_tokens": sum(u["output_tokens"] for u in ctx.usage),
        "cache_read_tokens": sum(u["cache_read_tokens"] for u in ctx.usage),
        "cache_creation_tokens": sum(u["cache_creation_tokens"] for u in ctx.usage),
        "cost_usd": (round(sum(u["cost_usd"] for u in ctx.usage), 4)
                     if all(u["cost_usd"] is not None for u in ctx.usage) else None),
        "duration_ms": sum(u["duration_ms"] for u in ctx.usage),
    }
    store.save(run_date, "usage.json", {"calls": ctx.usage, "totals": totals})
    store.save(run_date, "scenario_check.json", ctx.scenario_check)
    meta = {"run_date": run_date, "backend": backend_name, "models": models, "commit_sha": commit_sha(),
            "started_at_utc": started, "finished_at_utc": now_utc(), "status": status, "exit_code": exit_code,
            "warnings": ctx.warnings, "validation": {**ctx.numbers, "replaced_sentences": len(ctx.replacements)},
            "replacements": ctx.replacements, "agents_ok": sorted(r3),
            "brief_status": brief.get("status")}
    store.save(run_date, "run_meta.json", meta)

    scores = {"r1": {a: r1[a]["score"] for a in r1}, "r3": {a: r3[a]["final_score"] for a in r3}}
    fals = [{"owner": a, "kind": "falsifier", **f} for a, o in r3.items() for f in o["falsifiers"]]
    if cio and cio.get("output"):
        fals += [{"owner": "cio", "kind": "watchlist", "anchor_id": w["anchor_id"], "op": w["op"],
                  "threshold": w["threshold"], "horizon_weeks": None, "meaning_ko": w["why_ko"]}
                 for w in cio["output"]["watchlist"]]
    store.record(run_date, meta, [a.model_dump() for a in anchors], scores, fals, ctx.usage, s,
                 asset_views={"r1": {a: o.get("asset_views", []) for a, o in r1.items()},
                              "r3": {a: o.get("asset_views", []) for a, o in r3.items()}},
                 asset_calls=((cio or {}).get("output") or {}).get("asset_calls", []), scorecard=scorecard)
    return meta
