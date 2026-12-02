"""Persona fidelity test (REQ-05): answer questions whose positions are checkable in
public writing, then an LLM judge grades consistency.
Pass rule per person: 0 inconsistent and >= 2 consistent."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from council.config import agent_ids, resolve, settings
from council.debate import assets_text
from council.llm.base import Backend, LLMError, SchemaError
from council.personas import all_cards, card_prompt_text, load_fidelity
from council.prompts import render
from council.schemas import FidelityAnswer, FidelityJudgement
from council.store import write_json

log = logging.getLogger(__name__)


def passes(verdicts: list[str]) -> bool:
    return verdicts.count("inconsistent") == 0 and verdicts.count("consistent") >= 2


def run_agent(backend: Backend, agent: str, models: dict) -> dict[str, Any]:
    card = all_cards()[agent]
    system = render("agent_system", card=card, card_text=card_prompt_text(card), scale=settings()["score_scale"],
                    roster=[(a, all_cards()[a]["label_ko"]) for a in agent_ids()], assets_text=assets_text())
    results = []
    for q in load_fidelity(agent)["questions"]:
        try:
            ans, u1 = backend.complete(system, render("fidelity_answer", question=q["question_ko"]), FidelityAnswer,
                                       models["agent"], meta={"stage": "fidelity_answer", "agent": agent, "card": card})
            judge_user = render("fidelity_judge", name=card["name_en"], question=q["question_ko"],
                                expected=q["expected_position_ko"], answer=ans.answer_ko)
            ver, u2 = backend.complete("너는 공정하고 엄격한 평가자다. JSON만 출력한다.", judge_user, FidelityJudgement,
                                       models["judge"], meta={"stage": "fidelity_judge", "agent": agent})
            results.append({"id": q["id"], "question_ko": q["question_ko"], "expected_position_ko": q["expected_position_ko"],
                            "source_ids": q["source_ids"], "answer_ko": ans.answer_ko, "verdict": ver.verdict,
                            "rationale_ko": ver.rationale_ko,
                            "usage": {"answer": u1.to_dict(), "judge": u2.to_dict()}})
        except (LLMError, SchemaError) as e:
            results.append({"id": q["id"], "question_ko": q["question_ko"], "verdict": "error", "error": str(e)[:300]})
    verdicts = [r["verdict"] for r in results]
    return {"agent": agent, "results": results, "pass": passes(verdicts),
            "counts": {v: verdicts.count(v) for v in ("consistent", "partially", "inconsistent", "error")}}


def run_all(backend: Backend, backend_name: str, agents: list[str] | None = None,
            attempt_label: str = "initial") -> dict[str, Any]:
    models = settings()["models"]
    agents = agents or agent_ids()
    per = {a: run_agent(backend, a, models) for a in agents}
    total = sum(len(p["results"]) for p in per.values())
    cons = sum(p["counts"]["consistent"] for p in per.values())
    ts = datetime.now(timezone.utc)
    report = {"generated_at_utc": ts.strftime("%Y-%m-%dT%H:%M:%SZ"), "backend": backend_name,
              "attempt": attempt_label, "rule": "1인당 inconsistent 0개, consistent 2개 이상",
              "agents": per, "pass_count": sum(1 for p in per.values() if p["pass"]), "agent_count": len(per),
              "consistent_rate": round(cons / total, 3) if total else None}
    reports = resolve(settings()["paths"]["reports_dir"])
    sub = "fidelity_mock" if backend_name == "mock" else ""
    out_dir = reports / sub if sub else reports
    path = out_dir / f"fidelity_{ts:%Y-%m-%d_%H%M%S}_{attempt_label}.json"
    write_json(path, report)
    report["path"] = str(path)
    return report
