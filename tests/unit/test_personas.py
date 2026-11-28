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
