"""RV-06 calendar selection, B1 timing checker (US), RV-07 scenario structure and scoring."""
from __future__ import annotations

from datetime import date

from council import calendar as cal
from council import scenarios as sc
from council.schemas import Anchor
from council.timing import TimingContext, annotate_released, report_week, sentence_problems


def A(aid, value, obs, freq="daily", released=None, series=None):
    return Anchor(anchor_id=aid, series_key=series or aid, fred_id="X", label_ko=aid, value=value, unit="%",
                  decimals=2, display=f"{value}%", obs_date=obs, fetched_at_utc="t", source_url="u",
                  frequency=freq, freshness="fresh", released_at=released)


# ------------------------------------------------------------------ calendar
def test_calendar_file_is_official_and_complete():
    c = cal.load()
    assert c["checked_on"] == "2026-12-06"
    for e in c["events"]:
        assert e["source_url"].startswith(("https://www.federalreserve.gov/", "https://www.bls.gov/",
                                           "https://www.bea.gov/"))
        assert {"id", "date_et", "event_ko", "category", "related_anchor_ids"} <= set(e)
    assert max(e["date_et"] for e in c["events"]) >= "2027-12-01"


def test_kst_conversion_handles_daylight_saving():
    c = cal.load()
    ev = {e["id"]: e for e in c["events"]}
    assert (ev["cpi-2026-12-10"]["date_kst"], ev["cpi-2026-12-10"]["time_kst"]) == ("2026-12-10", "22:30")  # EST
    assert (ev["cpi-2027-06-10"]["date_kst"], ev["cpi-2027-06-10"]["time_kst"]) == ("2027-06-10", "21:30")  # EDT
    assert ev["fomc-2026-12-09"]["time_kst"] is None and "시각 미기재" in ev["fomc-2026-12-09"]["when_ko"]


def test_next_run_shows_fomc_dec_9():
    c = cal.load()
    ids = [e["id"] for e in cal.upcoming(date(2026, 12, 5), c)]
    assert ids == ["fomc-2026-12-09", "cpi-2026-12-10"]
    assert cal.upcoming(date(2026, 12, 12), c) == []          # quiet week before Dec 23


def test_prior_values_attach_latest_anchor():
    c = cal.load()
    ev = cal.with_prior_values(cal.upcoming(date(2026, 12, 5), c), [A("fed_upper", 4.0, "2026-12-04")])
    assert ev[0]["prior"] == [{"anchor_id": "fed_upper", "label_ko": "fed_upper", "display": "4.0%",
                               "obs_date": "2026-12-04"}]


def test_horizon_warning_within_60_days():
    c = cal.load()
    assert cal.horizon_warning(date(2026, 12, 5), c) is None
    w = cal.horizon_warning(date(2027, 11, 1), c)
    assert w and "2027-12-22" in w


# ------------------------------------------------------------------ timing
def test_report_week_for_saturday_run():
    assert report_week(date(2026, 12, 5)) == (date(2026, 11, 30), date(2026, 12, 4))


def test_annotate_released_uses_calendar_period():
    c = cal.load()
    out = annotate_released([A("unrate", 4.1, "2026-11-01", "monthly"), A("cpi_mom", 0.4, "2026-10-01", "monthly"),
                             A("ust10y", 4.8, "2026-12-04")], c)
    m = {a.anchor_id: a.released_at for a in out}
    assert m == {"unrate": "2026-12-04", "cpi_mom": None, "ust10y": "2026-12-04"}


def test_timing_checker_flags_wrong_week_and_unknown_date():
    anchors = [A("unrate", 4.1, "2026-11-01", "monthly", released="2026-12-04"),
               A("cpi_mom", 0.4, "2026-10-01", "monthly", released=None)]
    tc = TimingContext.build(date(2026, 12, 5), anchors)
    assert sentence_problems("이번 주 발표된 실업률이 올랐다.", ["unrate"], tc) == []
    assert sentence_problems("이번 주 발표된 CPI가 높았다.", ["cpi_mom"], tc)
    assert sentence_problems("CPI는 이번 주 발표가 없었다.", ["cpi_mom"], tc) == []          # negation
    assert sentence_problems("11월 17일 발표에서 물가가 올랐다.", ["cpi_mom"], tc)            # not an input date
    assert sentence_problems("12월 4일 고용보고서에서 실업률이 올랐다.", ["unrate"], tc) == []
    assert sentence_problems("지난주 발표된 실업률", ["unrate"], tc)


def test_timing_violation_is_replaced_in_pipeline(tmp_path):
    from council.timing import timing_violations
    from council.validate import replace_unverified
    from council.schemas import Falsifier
    anchors = [A("cpi_mom", 0.4, "2026-10-01", "monthly")]
    tc = TimingContext.build(date(2026, 12, 5), anchors)
    f = Falsifier(anchor_id="cpi_mom", op=">", threshold=0.5, horizon_weeks=4,
                  meaning_ko="이번 주 발표된 CPI가 반등했다. 조건을 넘으면 틀린 것이다.")
    v = timing_violations(f, tc)
    assert len(v) == 1
    out, log = replace_unverified(f, v, anchors)
    assert "이번 주" not in out.meaning_ko and "근거 지표 최신 값" in out.meaning_ko and log


# ------------------------------------------------------------------ scenarios
EVENTS = [{"id": "fomc-2026-12-09", "date_et": "2026-12-09", "event_ko": "FOMC", "related_anchor_ids": ["fed_upper", "ust2y"]},
          {"id": "cpi-2026-12-10", "date_et": "2026-12-10", "event_ko": "CPI", "related_anchor_ids": ["cpi_mom"]}]
CALLS = [{"asset": "us_equity", "horizon": "short", "view": "중립"}, {"asset": "ust_long", "horizon": "mid", "view": "확대"}]


def br(label, op, thr, aid="fed_upper", changes=None):
    return {"label": label, "anchor_id": aid, "op": op, "threshold": thr, "outcome_ko": "x", "changes": changes or []}


def good():
    return [{"event_id": "fomc-2026-12-09", "branches": [
        br("A", "<", 4.0, changes=[{"asset": "us_equity", "horizon": "short", "new_view": "확대"}]), br("B", ">=", 4.0)]}]


def test_valid_scenario_has_no_problems():
    assert sc.scenario_problems(good(), EVENTS, CALLS, {"fed_upper", "cpi_mom"}) == []


def test_scenario_rules():
    ids = {"fed_upper", "cpi_mom", "vix"}
    assert any("FOMC" in p for p in sc.scenario_problems([], EVENTS, CALLS, ids))
    bad = good(); bad[0]["branches"][1]["op"] = "<"
    assert any("반대 방향" in p for p in sc.scenario_problems(bad, EVENTS, CALLS, ids))
    bad = good(); bad[0]["branches"][1]["anchor_id"] = "vix"; bad[0]["branches"][0]["anchor_id"] = "vix"
    assert any("관련 지표가 아니다" in p for p in sc.scenario_problems(bad, EVENTS, CALLS, ids))
    bad = good(); bad[0]["branches"][0]["changes"][0]["new_view"] = "중립"
    assert any("현재 시각과 같다" in p for p in sc.scenario_problems(bad, EVENTS, CALLS, ids))
    bad = good(); bad[0]["branches"][0]["threshold"] = 3.5; bad[0]["branches"][0]["op"] = ">"
    bad[0]["branches"][1].update(op="<", threshold=4.0)
    assert any("동시에 참" in p for p in sc.scenario_problems(bad, EVENTS, CALLS, ids))
    bad = good(); bad[0]["event_id"] = "gdp-2026-12-23"
    assert any("일정 표에 없다" in p for p in sc.scenario_problems(bad, EVENTS, CALLS, ids))
    assert any("빈 목록" in p for p in sc.scenario_problems(good(), [], CALLS, ids))


def test_scoring_next_run():
    prev_cio = {"output": {"event_scenarios": good()}}
    # decision on 12-09 cut the upper bound to 3.75 → branch A happened
    chk = sc.check_previous("2026-12-05", prev_cio, EVENTS, [A("fed_upper", 3.75, "2026-12-10")])
    assert chk["items"][0]["outcome"] == "A"
    chk = sc.followthrough(chk, [{"asset": "us_equity", "horizon": "short", "view": "확대"}])
    assert chk["items"][0]["followthrough"][0]["followed"] is True
    # data not yet past the event date → pending, never judged early
    chk = sc.check_previous("2026-12-05", prev_cio, EVENTS, [A("fed_upper", 3.75, "2026-12-08")])
    assert chk["items"][0]["outcome"] == "판정 대기"
    chk = sc.check_previous("2026-12-05", prev_cio, EVENTS, [])
    assert chk["items"][0]["outcome"] == "판정 불가"
