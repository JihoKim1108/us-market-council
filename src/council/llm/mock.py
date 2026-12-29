"""mock backend: deterministic outputs built from REAL anchor values (test only).

Results are never published (watermarked, stored in data/runs_mock/). A fail plan can
inject faults per (stage, agent) for failure-injection tests:
  "schema"           -> always return schema-invalid JSON
  "auth"             -> raise AuthError
  "transient"        -> raise TransientError every time
  "transient_once"   -> raise TransientError on the first call only
  "fabricate_once"   -> include an invented number on the first generation only
  "fabricate_always" -> always include an invented number
"""
from __future__ import annotations

import math
from typing import Any

from council.llm.base import AuthError, Backend, RawResult, TransientError, Usage
from council.schemas import (Brief, CIOOutput, FidelityAnswer, FidelityJudgement, MoveReasons, R1Output, R2Output,
                             R3Output)

FABRICATED_SENTENCE = "실질 GDP 성장률은 3.4%로 둔화됐고 10년물은 4.9%에 머물렀다."


def _mid(card: dict) -> int:
    lo, hi = card["scoring_tendency"]["typical_range"]
    return int(math.floor((lo + hi) / 2 + 0.5))


def _usable(anchors: list) -> list:
    return [a for a in anchors if a.value is not None]


def _pick_anchors(card: dict, anchors: list, n: int) -> list:
    by_id = {a.anchor_id: a for a in _usable(anchors)}
    picked = [by_id[i["anchor_id"]] for i in card["indicators_watched"] if i["anchor_id"] in by_id]
    for a in _usable(anchors):
        if len(picked) >= n:
            break
        if a not in picked:
            picked.append(a)
    return picked[:n]


def _threshold(a, op: str) -> float:
    step = 10 ** -a.decimals
    bump = max(abs(a.value) * 0.05, step)
    t = a.value + bump if op == ">" else a.value - bump
    return round(t, a.decimals)


_MOCK_TILT = {  # score sign -> view per asset (deterministic test data)
    1: {"us_equity": "확대", "ust_long": "중립", "cash_short": "축소", "hy_credit": "확대", "usd": "중립"},
    -1: {"us_equity": "축소", "ust_long": "확대", "cash_short": "확대", "hy_credit": "축소", "usd": "중립"},
    0: {"us_equity": "중립", "ust_long": "중립", "cash_short": "중립", "hy_credit": "중립", "usd": "중립"},
}


def mock_asset_views(card: dict, score: int, anchors: list) -> list[dict]:
    from council.config import assets
    by_id = {a.anchor_id: a for a in _usable(anchors)}
    tilt = _MOCK_TILT[(score > 0) - (score < 0)]
    out = []
    for spec in assets()["assets"]:
        a = by_id.get(spec["anchor_id"])
        for h in ("short", "mid"):
            if (h == "short" and card.get("group") == "valuation") or a is None:
                out.append({"asset": spec["id"], "horizon": h, "view": "기권", "confidence": 0.0,
                            "rationale_ko": "이 프레임워크로는 이 기간의 판단 근거가 없다.",
                            "evidence_anchor_ids": [], "falsifier": None})
                continue
            out.append({"asset": spec["id"], "horizon": h, "view": tilt[spec["id"]], "confidence": 0.5,
                        "rationale_ko": f"{a.label_ko} {a.display}를 {card['lens']} 관점에서 본 시각이다.",
                        "evidence_anchor_ids": [a.anchor_id],
                        "falsifier": {"anchor_id": a.anchor_id, "op": ">", "threshold": _threshold(a, ">"),
                                      "horizon_weeks": 4 if h == "short" else 12,
                                      "meaning_ko": f"{a.label_ko}가 조건을 넘으면 시각을 재검토한다."}})
    return out


class MockBackend(Backend):
    name = "mock"

    def __init__(self, fail_plan: dict[tuple[str, str], str] | None = None) -> None:
        super().__init__()
        self.fail_plan = fail_plan or {}
        self.calls: list[dict[str, Any]] = []
        self.sleep = lambda s: None
        self._seen: set[tuple[str, str]] = set()

    def raw_call(self, system, user, json_schema, model, tools, meta) -> RawResult:
        stage, agent = meta.get("stage", ""), meta.get("agent", "")
        self.calls.append({"stage": stage, "agent": agent, "model": model, "tools": tools,
                           "regen": meta.get("regen", 0), "schema_attempt": meta.get("schema_attempt", 0)})
        plan = self.fail_plan.get((stage, agent)) or self.fail_plan.get((stage, "*"))
        key = (stage, agent)
        if plan == "auth":
            raise AuthError("Failed to authenticate: injected OAuth failure")
        if plan == "transient":
            raise TransientError("overloaded (injected)")
        if plan == "transient_once" and key not in self._seen:
            self._seen.add(key)
            raise TransientError("rate_limit (injected)")
        usage = Usage(model=f"mock-{model}", input_tokens=len(system + user) // 4, output_tokens=400,
                      cost_usd=0.0, duration_ms=1, attempts=1)
        if plan == "schema":
            return RawResult(data={"unexpected": True}, text="", usage=usage)
        fabricate = plan == "fabricate_always" or (plan == "fabricate_once" and meta.get("regen", 0) == 0)
        builder = {
            "brief": self._brief, "brief_moves": self._brief_moves, "r1": self._r1, "r2": self._r2, "r3": self._r3, "cio": self._cio,
            "fund_member": self._fund_member, "fund_review": self._fund_review, "fund_note": self._fund_note,
            "weekly_report": self._weekly_report, "weekly_view": self._weekly_view, "weekly_council": self._weekly_council,
            "fidelity_answer": self._fid_answer, "fidelity_judge": self._fid_judge,
        }[stage]
        data = builder(meta)
        if fabricate:
            if stage == "r1":
                data["core_thesis_ko"] += " " + FABRICATED_SENTENCE
            elif stage == "cio":
                data["one_line_summary_ko"] += " " + FABRICATED_SENTENCE
            elif stage == "r3":
                data["reason_ko"] += " " + FABRICATED_SENTENCE
        return RawResult(data=data, text="", usage=usage)

    # ------------------------------------------------------------ builders
    def _weekly_report(self, meta) -> dict:
        from council.weekly.report import code_text
        t = code_text(meta["rows"])
        return {**t, "lead_ko": t["lead_ko"] + " (테스트용)"}

    def _weekly_view(self, meta) -> dict:
        a = _pick_anchors(meta["card"], meta["anchors"], 1)[0]
        return {"tone": "긍정" if _mid(meta["card"]) > 0 else "경계" if _mid(meta["card"]) < -1 else "중립", "read_ko": "보고서를 읽은 결론입니다. (테스트용)", "focus_ko": f"{a.label_ko} {a.display}을 봅니다.",
                "worry_ko": "반대로 움직이면 틀립니다.", "evidence_anchor_ids": [a.anchor_id]}

    def _weekly_council(self, meta) -> dict:
        ids = meta["ids"]
        return {"headline_ko": "위원들의 해석이 갈렸습니다. (테스트용)", "common_ko": "함께 본 점입니다.", "question_ko": "주가가 비싼가?", "side_a_ko": "이익이 받쳐 줍니다.", "side_a_agents": ids[:2],
                "side_b_ko": "기대가 높습니다.", "side_b_agents": ids[-2:]}

    def _fund_member(self, meta) -> dict:
        a = _pick_anchors(meta["card"], meta["anchors"], 2)
        return {"dial": 0.5 if _mid(meta["card"]) > 0 else -0.5 if _mid(meta["card"]) < -2 else 0,
                "reason_ko": "숫자에 없는 사건을 반영했다. (테스트용)", "against_ko": "반대 근거가 있다. (테스트용)",
                "evidence_anchor_ids": [x.anchor_id for x in a],
                "exits": [{"anchor_id": a[0].anchor_id, "op": ">", "threshold": _threshold(a[0], ">"), "meaning_ko": "이 값을 넘으면 다시 본다."}],
                "lesson_ko": ""}

    def _fund_review(self, meta) -> dict:
        return {"objection_ko": "반대 이유가 있다. (테스트용)", "evidence_anchor_ids": [_usable(meta["anchors"])[0].anchor_id], "verdict": "절반만"}

    def _fund_note(self, meta) -> dict:
        return {"headline_ko": "주식을 조금 덜 담았다. 값이 비싸기 때문이다. (테스트용)", "summary_ko": "테스트용 설명이다.",
                "reasons": [{"title_ko": f"이유 {k}", "detail_ko": "테스트용 이유다."} for k in ("가", "나", "다")],
                "question_ko": "주식이 비싼가?", "side_a_ko": "이익이 받쳐 준다.", "side_b_ko": "기대가 지나치다."}

    def _brief(self, meta) -> dict:
        anchors = [a for a in _usable(meta["anchors"]) if a.frequency == "daily" and not a.derived]
        events = []
        for a in anchors[:6]:
            events.append({
                "date": a.obs_date, "title_ko": f"FRED 관측 갱신: {a.label_ko}",
                "summary_ko": f"{a.label_ko} 최신 관측이 FRED에 게시됐다. (테스트용 mock 브리프)",
                "category": "기타", "source_url": a.source_url, "source_name": "FRED (St. Louis Fed)"})
        return Brief(as_of=meta["run_date"], events=events).model_dump()

    def _brief_moves(self, meta) -> dict:
        """첫 항목만 출처가 있고 나머지는 '확인하지 못함'(두 화면을 모두 시험한다)."""
        return MoveReasons.model_validate({"reasons": [
            {"move_id": m["id"], "found": i == 0, "reason_ko": "테스트용 이유다." if i == 0 else "",
             "date": m["obs_date"] if i == 0 else "", "source_url": "https://fred.stlouisfed.org/" if i == 0 else "",
             "source_name": "FRED" if i == 0 else ""} for i, m in enumerate(meta["moves"])]}).model_dump()

    def _r1(self, meta) -> dict:
        card, anchors = meta["card"], meta["anchors"]
        score = _mid(card)
        ev = _pick_anchors(card, anchors, 4)
        f_anchors = ev[:2]
        out = {
            "score": score,
            "stance_label_ko": "조건부 낙관" if score > 0 else "신중" if score < 0 else "중립",
            "core_thesis_ko": (f"{card['lens']} 렌즈로 보면 {ev[0].label_ko}가 {ev[0].display}로 핵심 판단 근거다. "
                               f"{ev[1].label_ko} {ev[1].display}도 함께 본다."),
            "evidence": [{"anchor_id": a.anchor_id,
                          "interpretation_ko": f"{a.label_ko} {a.display}({a.obs_date} 관측)는 {card['lens']} 관점의 점검 지표다."}
                         for a in ev],
            "key_risks_ko": [f"{card['known_biases'][0]}", f"{ev[-1].label_ko}의 방향 전환"],
            "falsifiers": [{"anchor_id": a.anchor_id, "op": ">" if i == 0 else "<",
                            "threshold": _threshold(a, ">" if i == 0 else "<"), "horizon_weeks": 4,
                            "meaning_ko": f"{a.label_ko}가 조건을 충족하면 현재 판단을 재검토한다."}
                           for i, a in enumerate(f_anchors)],
            "horizon_views": {"short_1_4w_ko": f"단기에는 {ev[0].label_ko} 흐름을 주시한다.",
                              "mid_3_12m_ko": f"중기에는 {card['core_beliefs'][0]['text_ko']}"},
            "confidence": 0.6,
            "claims": [{"claim_id": f"c{i + 1}", "text_ko": f"{a.label_ko} {a.display}는 {card['lens']} 측면의 신호다."}
                       for i, a in enumerate(ev[:3])],
            "asset_views": mock_asset_views(card, score, anchors),
        }
        return R1Output.model_validate(out).model_dump()

    def _r2(self, meta) -> dict:
        reb = []
        for t in meta["targets"]:
            claim = t["claims"][0]
            reb.append({"target_agent": t["agent"], "target_claim_id": claim["claim_id"],
                        "argument_ko": f"{meta['card']['lens']} 관점에서 보면 이 주장은 다른 지표와 함께 해석해야 한다.",
                        "evidence_anchor_ids": [t["evidence_anchor_ids"][0]]})
        return R2Output.model_validate({"rebuttals": reb[:2], "concessions_ko": ["상대 지표 선택의 타당성은 인정한다."]}).model_dump()

    def _r3(self, meta) -> dict:
        me, r1 = meta["agent"], meta["r1_scores"]
        own = r1[me]
        agrees = [{"agent": a, "reason_ko": "점수와 근거가 가깝다."} for a, s in r1.items() if a != me and abs(s - own) <= 1]
        dis = [{"agent": a, "reason_ko": "판단 방향이 다르다."} for a, s in r1.items() if a != me and abs(s - own) >= 4]
        r1_out = meta["own_r1"]
        out = {"final_score": own, "changed": False,
               "reason_ko": "받은 반박을 검토했지만 핵심 근거가 유지되어 점수를 유지한다.",
               "falsifiers": r1_out["falsifiers"], "agrees_with": agrees[:6], "disagrees_with": dis[:6],
               "responses": [{"from_agent": src, "claim_id": cid, "verdict": "부분 수용",
                              "note_ko": "지적한 위험은 인정하지만 핵심 판단은 유지한다."}
                             for src, cid in dict.fromkeys(tuple(k) for k in meta.get("received", []))],
               "asset_views": r1_out["asset_views"]}
        return R3Output.model_validate(out).model_dump()

    def _cio(self, meta) -> dict:
        r3, anchors = meta["r3"], meta["anchors"]
        order = sorted(r3, key=lambda a: (r3[a]["final_score"], a))
        windows = []
        for i in range(len(order)):
            for j in range(i + 4, len(order) + 1):
                grp = order[i:j]
                if r3[grp[-1]]["final_score"] - r3[grp[0]]["final_score"] <= 3:
                    windows.append(grp)
        windows.sort(key=lambda g: -len(g))
        chosen = []
        for w in windows:
            if all(set(w) != set(c) for c in chosen):
                chosen.append(w)
            if len(chosen) == 2:
                break
        usable = _usable(anchors)
        cons = [{"title_ko": f"합의 {k + 1}: 데이터 확인 우선", "detail_ko": "지지 위원들은 앵커 지표 확인을 우선한다.",
                 "supporting_agents": g} for k, g in enumerate(chosen)]
        lo, hi = order[: len(order) // 2], order[len(order) // 2:]
        conf = [{"axis_title_ko": "성장 대 밸류에이션", "side_a_agents": hi, "side_b_agents": lo,
                 "detail_ko": "성장 지표를 중시하는 쪽과 밸류에이션·금리를 중시하는 쪽이 갈린다."},
                {"axis_title_ko": "금리 경로", "side_a_agents": hi[:2], "side_b_agents": lo[:2],
                 "detail_ko": "장기금리 해석이 다르다."}]
        watch = [{"title_ko": f"{a.label_ko} 점검", "anchor_id": a.anchor_id, "op": ">",
                  "threshold": _threshold(a, ">"), "why_ko": f"{a.label_ko} 변화가 국면 판단을 바꿀 수 있다."}
                 for a in usable[:3]]
        out = {"regime_label_ko": "혼조 국면(테스트)", "consensus": cons, "conflicts": conf,
               "short_term": {"title_ko": "단기 관망", "detail_ko": "단기에는 지표 확인이 우선이다.", "tag_ko": "중립"},
               "mid_term": {"title_ko": "중기 조건부", "detail_ko": "중기 판단은 반증 조건 점검에 달려 있다.", "tag_ko": "조건부"},
               "watchlist": watch, "what_would_change_view_ko": "반증 조건이 다수 발동하면 견해를 바꾼다.",
               "one_line_summary_ko": "mock 백엔드 테스트 결론: 위원회는 혼조 판단.",
               "asset_calls": self._asset_calls(meta),
               "plain": {"headline_ko": "지금은 지켜볼 때다(테스트)", "summary_ko": "좋은 신호와 나쁜 신호가 섞여 있다. 지표를 더 확인한다.",
                         "reasons": [{"title_ko": t, "detail_ko": "테스트용 설명이다."}
                                     for t in ("성장은 버틴다", "금리가 부담이다", "가격이 싸지 않다")],
                         "question_ko": "성장이 비싼 가격을 이길까?", "side_a_ko": "성장이 이어지면 괜찮다.",
                         "side_b_ko": "금리가 높아 가격이 부담이다."}}
        out["event_scenarios"] = self._scenarios(meta, out["asset_calls"])
        return CIOOutput.model_validate(out).model_dump()

    def _scenarios(self, meta, calls) -> list[dict]:
        by_id = {a.anchor_id: a for a in _usable(meta["anchors"])}
        events = sorted(meta.get("events") or [], key=lambda e: (not e["id"].startswith("fomc-"), e["date_et"]))
        view = {(c["asset"], c["horizon"]): c["view"] for c in calls}
        out = []
        for e in events:
            a = next((by_id[r] for r in e.get("related_anchor_ids", []) if r in by_id), None)
            if a is None:
                continue
            cur = view.get(("us_equity", "short"))
            new = "중립" if cur != "중립" else "축소"
            thr = _threshold(a, ">")
            out.append({"event_id": e["id"], "branches": [
                {"label": "A", "anchor_id": a.anchor_id, "op": ">", "threshold": thr,
                 "outcome_ko": f"{a.label_ko}가 직전보다 높게 나오는 경우다.",
                 "changes": [{"asset": "us_equity", "horizon": "short", "new_view": new}]},
                {"label": "B", "anchor_id": a.anchor_id, "op": "<=", "threshold": thr,
                 "outcome_ko": f"{a.label_ko}가 직전 이하로 나오는 경우다.", "changes": []}]})
            if len(out) == 3:
                break
        return out

    def _asset_calls(self, meta) -> list[dict]:
        from council.config import assets
        dist = (meta.get("stats") or {}).get("assets") or {}
        by_id = {a.anchor_id: a for a in _usable(meta["anchors"])}
        calls = []
        for spec in assets()["assets"]:
            a = by_id.get(spec["anchor_id"]) or next(iter(by_id.values()))
            for h in ("short", "mid"):
                d = (dist.get(spec["id"]) or {}).get(h) or {}
                view = d.get("plurality") or "판단 보류"
                new = "중립" if view != "중립" else "축소"
                calls.append({"asset": spec["id"], "horizon": h, "view": view,
                              "rationale_ko": "위원 다수 시각과 근거를 따른다.", "majority_note_ko": "",
                              "trigger": {"anchor_id": a.anchor_id, "op": ">", "threshold": _threshold(a, ">"),
                                          "new_view": new, "meaning_ko": f"{a.label_ko}가 조건을 넘으면 시각을 바꾼다."}})
        return calls

    def _fid_answer(self, meta) -> dict:
        card = meta["card"]
        return FidelityAnswer(answer_ko=" ".join(b["text_ko"] for b in card["core_beliefs"][:2])).model_dump()

    def _fid_judge(self, meta) -> dict:
        return FidelityJudgement(verdict="consistent", rationale_ko="mock 판정").model_dump()
