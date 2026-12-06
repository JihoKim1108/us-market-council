import json

import pytest

from council.schemas import CIOOutput, R1Output
from council.validate import (UNVERIFIED_MARK, NumberValidator, consensus_problems, enforce_quotes, extract_numbers,
                              fallback_sentence, replace_unverified, scrub_legacy_marks)
from tests.conftest import FIXTURES


@pytest.fixture
def nv(anchors):
    return NumberValidator(anchors)


@pytest.mark.parametrize("text", [
    "10년물 금리는 4.85%로 1주간 22bp 하락했다.",
    "10년물은 4.9% 수준이다.",                       # rounding one digit coarser
    "2026년 3분기 실질 GDP는 4.3%였다.",
    "S&P 500은 7,182.78로 52주 고점 7,818.93 대비 8.1% 낮다.",
    "비농업 고용은 16.5만 명 증가했다.",
    "비농업 고용은 +165천 명 증가했다.",
    "신규 청구는 18.9만 건, 4주 평균 196,000건이다.",
    "1~4주 관점에서 +2점, 3~12개월 관점은 유보한다.",
    "연준 목표 2%를 웃돌아 25bp 인하는 어렵다.",
    "VIX 26.80, 하이일드 스프레드 3.77%p, 장단기차 0.25%p(25bp).",
    "2026-11-25 기준, 11월 25일 관측, 10년물·30년물 비교.",
    "기준금리 3.75~4.00% 범위.",
    "ust10y_chg_1w_bp 앵커를 본다. 7×7 행렬과 R2 반박.",
    "Q4 2026 분기 EPS 증가율 추정을 본다. 2026Q3 실적도 본다.",
])
def test_valid_numbers_pass(nv, text):
    rep = nv.check_text(text)
    assert rep.ok, [v.token for v in rep.violations]


@pytest.mark.parametrize("text,bad", [
    ("GDP는 3.4%로 둔화됐다.", "3.4"),
    ("S&P 500은 7,200 부근이다.", "7,200"),     # too coarse for 7,182.78
    ("10년물은 1주간 11bp 올랐다.", "11"),
    ("10년물은 4.95%다.", "4.95"),
    ("유가가 15% 급락할 것", "15"),
    ("선행 PER 21.5배", "21.5"),
    ("S&P 500 목표 8,250", "8,250"),
    ("고용이 25만 명 늘었다.", "25"),
])
def test_invented_numbers_caught(nv, text, bad):
    rep = nv.check_text(text)
    assert [v.token for v in rep.violations] == [bad]


def test_fabricated_fixture_caught_100_percent(nv):
    fx = json.loads((FIXTURES / "bad_outputs" / "r1_fabricated.json").read_text())
    out = R1Output.model_validate(fx["output"])
    rep = nv.with_thresholds(out.falsifiers).check(out)
    caught = sorted(v.token for v in rep.violations)
    assert caught == sorted(fx["fabricated_tokens"])


def test_declared_thresholds_allowed(nv):
    out = R1Output.model_validate(json.loads((FIXTURES / "bad_outputs" / "r1_fabricated.json").read_text())["output"])
    rep = nv.with_thresholds(out.falsifiers).check(out)
    assert "5.25" not in [v.token for v in rep.violations]
    assert "4.5" not in [v.token for v in rep.violations]


def test_replace_unverified_uses_deterministic_anchor_sentence(nv, anchors):
    """RV-04: a sentence that still fails after regeneration is replaced, never marked."""
    out = R1Output.model_validate(json.loads((FIXTURES / "bad_outputs" / "r1_fabricated.json").read_text())["output"])
    rep = nv.with_thresholds(out.falsifiers).check(out)
    assert rep.violations
    fixed, log = replace_unverified(out, rep.violations, anchors)
    dumped = json.dumps(fixed.model_dump(), ensure_ascii=False)
    assert UNVERIFIED_MARK not in dumped and "미검증" not in dumped
    assert len(log) >= 1 and all("근거 지표 최신 값" in r["replacement"] for r in log)
    # the replacement itself passes the numeric cross-check
    assert nv.with_thresholds(fixed.falsifiers).check(fixed).ok
    # untouched sentences stay as they were
    assert fixed.claims[2].text_ko == out.claims[2].text_ko
    # deterministic: same input -> same output
    again, _ = replace_unverified(out, rep.violations, anchors)
    assert again.model_dump() == fixed.model_dump()


def test_fallback_sentence_uses_nearest_anchor(anchors):
    amap = {a.anchor_id: a for a in anchors}
    s = fallback_sentence(["ust10y", "hy_oas", "vix"], amap)
    assert s.startswith("근거 지표 최신 값: ") and amap["ust10y"].display in s and amap["hy_oas"].display in s
    assert amap["vix"].label_ko not in s          # at most two anchors
    assert fallback_sentence([], amap) == "이 판단의 수치 근거는 위 앵커 표를 따른다."


def test_scrub_legacy_marks(anchors):
    amap = {a.anchor_id: a for a in anchors}
    t = f"첫 문장이다. [{UNVERIFIED_MARK}] 선행 EPS는 7.7% 늘었다. 마지막 문장이다."
    out = scrub_legacy_marks(t, ["ust10y"], amap)
    assert "미검증" not in out and "7.7%" not in out and out.startswith("첫 문장이다.") and out.endswith("마지막 문장이다.")


def test_number_extraction_units():
    toks = extract_numbers("고용 16.5만 명, 청구 189,000건, 금리 −0.22%p, 변화 -22bp")
    assert [(t.scaled, t.unit) for t in toks] == [(165000.0, "만명"), (189000.0, "건"), (-0.22, "%p"), (-22.0, "bp")]


def test_quote_rule_removes_unregistered_quotes():
    out = R1Output.model_validate(json.loads((FIXTURES / "bad_outputs" / "r1_fabricated.json").read_text())["output"])
    data = out.model_dump()
    data["core_thesis_ko"] = '막스의 관점에서 시장은 "lofty but not nutty" 상태이며 "가격은 중요하지 않다"는 심리가 퍼졌다.'
    fixed, removed = enforce_quotes(R1Output.model_validate(data), ["lofty but not nutty"])
    assert '"lofty but not nutty"' in fixed.core_thesis_ko
    assert '"가격은 중요하지 않다"' not in fixed.core_thesis_ko and "가격은 중요하지 않다" in fixed.core_thesis_ko
    assert removed == ["가격은 중요하지 않다"]


def _r3(dis=None, agr=None):
    agents = ["a", "b", "c", "d", "e"]
    default_agr = {"a": ["b"], "b": ["a"], "c": ["d"], "d": ["c"], "e": ["a"]}
    agr = default_agr if agr is None else agr
    rel = lambda m, x: [{"agent": y, "reason_ko": "."} for y in m.get(x, [])]  # noqa: E731
    return {x: {"final_score": 0, "agrees_with": rel(agr, x), "disagrees_with": rel(dis or {}, x)} for x in agents}


def test_consensus_needs_four_supporters():
    assert consensus_problems({"supporting_agents": ["a", "b", "c", "d"]}, _r3()) == []
    assert consensus_problems({"supporting_agents": ["a", "b", "c"]}, _r3())


def test_consensus_allows_single_overall_disagreement():
    assert consensus_problems({"supporting_agents": ["a", "b", "c", "d"]}, _r3({"a": ["d"]})) == []


def test_consensus_rejects_mutual_disagreement():
    probs = consensus_problems({"supporting_agents": ["a", "b", "c", "d"]}, _r3({"a": ["c", "d"]}))
    assert any("과반" in p for p in probs)


def test_consensus_requires_positive_alignment():
    probs = consensus_problems({"supporting_agents": ["a", "b", "c", "d"]}, _r3(agr={"a": ["b"], "b": ["a"], "c": ["d"]}))
    assert any("d 는 R3에서 다른 지지자 누구와도 공감" in p for p in probs)


def test_consensus_rejects_unknown_agent():
    assert consensus_problems({"supporting_agents": ["a", "b", "c", "zz"]}, _r3())


def test_response_problems():
    from council.validate import response_problems
    rec = [("b", "c2"), ("m", "c2")]
    ok = [{"from_agent": "b", "claim_id": "c2"}, {"from_agent": "m", "claim_id": "c2"}]
    assert response_problems(ok, rec) == []
    assert any("누락" in p for p in response_problems(ok[:1], rec))
    assert any("2개" in p for p in response_problems(ok + ok[:1], rec))
    assert any("받지 않은" in p for p in response_problems(ok + [{"from_agent": "z", "claim_id": "c1"}], rec))
    assert response_problems([], []) == []


def test_thousands_anchor_quoted_with_its_own_display():
    """Regression (found in the v2 mock run): '−6천 명' failed against the payrolls anchor −6 (천 명)."""
    from council.schemas import Anchor
    from council.validate import NumberValidator
    a = Anchor(anchor_id="payrolls_chg", series_key="payrolls", fred_id="PAYEMS", label_ko="비농업 고용 증감", value=-6.0,
               unit="천 명", decimals=0, display="−6천 명", obs_date="2026-11-01", fetched_at_utc="t", source_url="u",
               frequency="monthly", freshness="fresh", derived=True)
    nv = NumberValidator([a])
    assert nv.check_text("비농업 고용은 −6천 명으로 줄었다.").ok
    assert nv.check_text("고용이 6,000명 줄었다.").ok
    assert not nv.check_text("고용이 7천 명 줄었다.").ok
    assert not nv.check_text("고용이 6만 명 줄었다.").ok
