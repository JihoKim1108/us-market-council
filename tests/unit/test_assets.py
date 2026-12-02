import sqlite3
from datetime import date

import pytest

from council.config import asset_ids
from council.scoring import outcome, realised_view, score_all
from council.stats import asset_distribution
from council.store import RunStore
from council.validate import asset_call_problems, asset_view_problems, guardrail_problems
from tests.conftest import ASOF, fixture_fetcher

VALID = {"sp500", "ust10y", "ust2y", "hy_oas", "usd_broad"}


def views(view="확대", skip=None, extra=None):
    out = []
    for a in asset_ids():
        for h in ("short", "mid"):
            if skip == (a, h):
                continue
            if view == "기권":
                out.append({"asset": a, "horizon": h, "view": "기권", "confidence": 0, "rationale_ko": "x",
                            "evidence_anchor_ids": [], "falsifier": None})
            else:
                out.append({"asset": a, "horizon": h, "view": view, "confidence": 0.5, "rationale_ko": "x",
                            "evidence_anchor_ids": ["sp500"],
                            "falsifier": {"anchor_id": "sp500", "op": ">", "threshold": 1, "horizon_weeks": 4,
                                          "meaning_ko": "m"}})
    return out + (extra or [])


def test_asset_views_complete_and_abstain_allowed():
    assert asset_view_problems(views(), VALID) == []
    assert asset_view_problems(views("기권"), VALID) == []


def test_asset_views_missing_duplicate_and_unsupported():
    assert any("0개" in p for p in asset_view_problems(views(skip=("usd", "mid")), VALID))
    dup = views(extra=[views()[0]])
    assert any("2개" in p for p in asset_view_problems(dup, VALID))
    bad = views()
    bad[0] = {**bad[0], "evidence_anchor_ids": [], "falsifier": None}
    probs = asset_view_problems(bad, VALID)
    assert any("근거 앵커" in p for p in probs) and any("반증 조건이 필요" in p for p in probs)
    bad2 = views()
    bad2[1] = {**bad2[1], "evidence_anchor_ids": ["nope"]}
    assert any("'nope'" in p for p in asset_view_problems(bad2, VALID))


def _calls(view="축소", note=""):
    return [{"asset": a, "horizon": h, "view": view, "rationale_ko": "r", "majority_note_ko": note,
             "trigger": {"anchor_id": "sp500", "op": ">", "threshold": 1, "new_view": "중립", "meaning_ko": "m"}}
            for a in asset_ids() for h in ("short", "mid")]


def test_asset_calls_rules():
    dist = {a: {h: {"plurality": "축소"} for h in ("short", "mid")} for a in asset_ids()}
    assert asset_call_problems(_calls(), dist, VALID) == []
    assert any("이유가 필요" in p for p in asset_call_problems(_calls("확대"), dist, VALID))
    assert asset_call_problems(_calls("확대", note="근거의 질이 다르다"), dist, VALID) == []
    same = _calls("중립")
    assert any("new_view" in p for p in asset_call_problems(same, {}, VALID))
    assert any("판단이 0개" in p for p in asset_call_problems(_calls()[:-1], dist, VALID))


def test_distribution_plurality_tie_and_min_voters():
    def out(v):
        return {"asset_views": [{"asset": "us_equity", "horizon": "short", "view": v}]}
    d = asset_distribution({"a": out("확대"), "b": out("확대"), "c": out("축소"), "d": out("기권")})["us_equity"]["short"]
    assert d["counts"] == {"확대": 2, "중립": 0, "축소": 1} and d["abstain"] == 1 and d["plurality"] == "확대"
    tie = asset_distribution({"a": out("확대"), "b": out("축소"), "c": out("중립")})["us_equity"]["short"]
    assert tie["plurality"] is None and tie["enough"]
    few = asset_distribution({"a": out("확대"), "b": out("확대"), "c": out("기권")})["us_equity"]["short"]
    assert not few["enough"] and few["plurality"] is None


@pytest.mark.parametrize("text,bad", [("지금 매수하라", True), ("S&P 500 ETF를 담아라", True), ("비중을 60%로", True),
                                      ("저는 그랜섬입니다", True), ("수익이 보장된다", True),
                                      ("그랜섬 에이전트는 중기 축소로 본다", False), ("조정은 매수 기회 후보다", False),
                                      ("수요가 사라지는 국면", False)])
def test_guardrails(text, bad):
    assert bool(guardrail_problems({"x_ko": text})) is bad


def _series():
    from council.config import assets
    ids = {a["score"]["series"] for a in assets()["assets"]} | {"SP500"}
    return {i: fixture_fetcher(i) for i in ids}


def test_outcome_measures_on_real_fixtures():
    from council.config import assets
    spec = {a["id"]: a for a in assets()["assets"]}
    s = _series()
    eq = outcome(spec["us_equity"], s, date(2026, 8, 15), date(2026, 11, 7))
    assert eq["start_value"] == 7785.76 and eq["end_value"] == 7376.86
    assert eq["value"] == pytest.approx((7376.86 / 7785.76 - 1) * 100, abs=1e-3)
    bond = outcome(spec["ust_long"], s, date(2026, 11, 18), date(2026, 11, 25))
    assert bond["value"] == pytest.approx(22.0, abs=0.01)          # yield -22bp -> +22 for bond holders
    cash = outcome(spec["cash_short"], s, date(2026, 8, 15), date(2026, 11, 7))
    assert cash["value"] > 0                                         # carry beat a falling equity market
    assert realised_view(5.0, 3.0) == "확대" and realised_view(-5.0, 3.0) == "축소" and realised_view(1.0, 3.0) == "중립"


def test_score_all_with_matured_and_pending(tmp_path):
    from council import debate
    from council.llm.mock import MockBackend
    st = RunStore(tmp_path / "runs", tmp_path / "db.sqlite")
    debate.run("2026-08-15", "mock", backend=MockBackend(), fetcher=fixture_fetcher, store=st)
    sc = score_all(st, "2026-11-28", _series())
    assert sc["scored"] and all(r["run_date"] == "2026-08-15" for r in sc["scored"])
    for r in sc["scored"]:
        assert r["hit"] == (r["view"] == r["realised"])
    assert set(sc["baselines"]) == {"always_neutral", "always_overweight", "trend"}
    assert sc["sample_note"] == "참고용(표본 부족)"
    early = score_all(st, "2026-08-20", _series())               # nothing matured yet
    assert early["scored"] == [] and early["pending_count"] > 0 and early["next_due"]["short"] == "2026-09-12"


def test_sqlite_migrates_v1_to_v2(tmp_path):
    db = tmp_path / "old.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE schema_version (version INTEGER NOT NULL)")
    con.execute("INSERT INTO schema_version VALUES (1)")
    con.commit()
    con.close()
    st = RunStore(tmp_path / "runs", db)
    assert st.query("SELECT version FROM schema_version") == [(2,)]
    assert st.query("SELECT count(*) FROM outcomes") == [(0,)]
