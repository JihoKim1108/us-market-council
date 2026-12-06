import pytest

from council.config import agent_ids
from council.personas import all_cards, card_problems, load_fidelity, word_count

AGENTS = agent_ids()


def test_seven_agents():
    assert AGENTS == ["yardeni", "sonders", "mauboussin", "elerian", "marks", "dalio", "grantham"]


@pytest.mark.parametrize("agent", AGENTS)
def test_card_valid(agent, amap):
    card = all_cards()[agent]
    assert card["id"] == agent
    assert card_problems(card, set(amap)) == []


@pytest.mark.parametrize("agent", AGENTS)
def test_card_source_counts(agent):
    card = all_cards()[agent]
    primary = [s for s in card["sources"] if s["primary"]]
    assert len(primary) >= 5
    assert sum(1 for s in primary if str(s["date"])[:4] in ("2025", "2026")) >= 2
    pids = {s["id"] for s in primary}
    assert all(set(st["source_ids"]) & pids for st in card["recent_public_stance"])
    assert card["affiliation_checked_on"]
    assert all(b["source_ids"] for b in card["core_beliefs"])


@pytest.mark.parametrize("agent", AGENTS)
def test_card_quotes_short_and_one_per_source(agent):
    for s in all_cards()[agent]["sources"]:
        q = s.get("quote")
        if q:
            assert isinstance(q, str) and word_count(q) < 15


@pytest.mark.parametrize("agent", AGENTS)
def test_fidelity_set(agent):
    fid = load_fidelity(agent)
    card_ids = {s["id"] for s in all_cards()[agent]["sources"]}
    assert fid["agent"] == agent and len(fid["questions"]) >= 3
    for q in fid["questions"]:
        assert q["expected_position_ko"] and q["source_ids"]
        assert set(q["source_ids"]) <= card_ids


def test_problem_detector_catches_bad_card():
    card = dict(all_cards()["marks"])
    card["sources"] = card["sources"][:2]
    assert card_problems(card)
    bad = dict(all_cards()["marks"])
    bad["core_beliefs"] = [dict(b, source_ids=["nope"]) for b in bad["core_beliefs"]]
    assert any("unknown source id" in p for p in card_problems(bad))


def test_problem_detector_requires_primary_sources():
    import copy
    card = copy.deepcopy(all_cards()["yardeni"])
    for src in card["sources"]:
        if src["id"].startswith("yardeni-meltup"):
            src["primary"] = False
    assert any("primary" in p for p in card_problems(card))


def test_rv09_new_anchor_mapping():
    """RV-09 minimum mapping of the earnings/valuation anchors."""
    want = {"yardeni": {"fwd_eps", "fwd_eps_chg_4w_pct"}, "mauboussin": {"fwd_pe", "fwd_eps_chg_4w_pct"},
            "grantham": {"fwd_pe", "erp_proxy"}, "marks": {"erp_proxy"}}
    cards = all_cards()
    for agent, ids in want.items():
        assert ids <= {i["anchor_id"] for i in cards[agent]["indicators_watched"]}, agent


def test_missing_data_claim_detected_only_when_data_exists(anchors):
    from council.validate import missing_data_violations
    obj = {"core_thesis_ko": "선행 EPS 추정치는 앵커 표에 없어 이익 판단을 보류한다. 금리는 높다."}
    assert len(missing_data_violations(obj, anchors)) == 1
    no_eps = [a for a in anchors if not a.anchor_id.startswith(("fwd_eps", "eps_growth"))]
    assert missing_data_violations(obj, no_eps) == []
    assert missing_data_violations({"x_ko": "시가총액/GDP는 앵커 표에 없다."}, anchors) == []
