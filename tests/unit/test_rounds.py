"""D-034: hit rate before (R1) and after (R3) the debate, from stored outputs only."""
import copy

from council.scoring import round_pairs, round_summary
from council.site.brief import rounds_vm

D = "2026-01-03"


def _views(**kw):
    return {"asset_views": [{"asset": a, "horizon": "short", "view": v} for a, v in kw.items()]}


def _run(r1, r3, d=D):
    return {"run_date": d, "r1": {"outputs": r1}, "r3": {"outputs": r3}}


def _sc(agent="a", d=D, **real):
    return {"scored": [{"run_date": d, "owner": agent, "asset": k, "horizon": "short", "realised": v} for k, v in real.items()]}


RUN = _run({"a": _views(us_equity="축소", ust_long="중립", cash_short="확대", hy_credit="축소", usd="기권")},
           {"a": _views(us_equity="중립", ust_long="축소", cash_short="확대", hy_credit="중립", usd="확대")})
SC = _sc(us_equity="중립", ust_long="중립", cash_short="확대", hy_credit="확대", usd="확대")


def test_each_changed_view_is_improved_worsened_or_missed_twice():
    data = round_pairs([RUN], SC, "2026-02-07")
    s = round_summary(data["pairs"])
    assert (s["n"], s["changed"], s["scored"], s["changed_scored"]) == (4, 3, 4, 3)
    assert (s["improved"], s["worsened"], s["both_missed"]) == (1, 1, 1)
    assert (s["r1_hits"], s["r3_hits"]) == (2, 2) and s["r3_hits"] - s["r1_hits"] == s["improved"] - s["worsened"]


def test_a_view_given_in_only_one_round_is_left_out_of_both_rates():
    data = round_pairs([RUN], SC, "2026-02-07")
    assert data["one_sided"] == 1 and all(p["asset"] != "usd" for p in data["pairs"])


def test_later_runs_are_ignored_and_input_is_not_changed():
    later = _run(RUN["r1"]["outputs"], RUN["r3"]["outputs"], "2026-03-07")
    before = copy.deepcopy((RUN, SC))
    data = round_pairs([later, RUN], SC, "2026-02-07")
    assert data["runs"] == 1 and {p["run_date"] for p in data["pairs"]} == {D}
    assert (RUN, SC) == before


def test_another_agents_outcome_is_not_borrowed():
    assert round_summary(round_pairs([RUN], _sc("b", us_equity="중립"), "2026-02-07")["pairs"])["scored"] == 0


def test_page_text_before_and_after_scoring():
    vm = rounds_vm([RUN], None, D, {"a": "가 에이전트"})
    assert vm["rows"] == [] and "가장 이른 예정일 1/31" in vm["verdict"] and not vm["note"]
    vm = rounds_vm([RUN], SC, "2026-02-07", {"a": "가 에이전트"})
    assert vm["rows"][0]["r1"] == "50% (2/4)" and vm["rows"][0]["r3"] == "50% (2/4)" and vm["rows"][1]["r1"] == "채점 전"
    assert "맞게 됨 1건, 틀리게 됨 1건, 전후 모두 틀림 1건" in vm["verdict"] and vm["note"]
    assert {c["result"] for c in vm["changes"]} == {"실제 중립: 맞게 됨", "실제 중립: 틀리게 됨", "실제 확대: 전후 모두 틀림"}


def test_scored_but_unchanged_views_say_the_rates_are_equal():
    vm = rounds_vm([RUN], _sc(cash_short="확대"), "2026-02-07", {})
    assert "그때까지 전후 적중률은 같습니다" in vm["verdict"] and vm["rows"][0]["changed"] == "0건"
    assert rounds_vm([_run({}, {})], None, D, {}) is None
