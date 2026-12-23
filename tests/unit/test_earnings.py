"""FactSet Earnings Insight collector (RV-08): parsing, history, 4-week change, failure handling."""
from __future__ import annotations

from datetime import date

import pytest

from council.data import earnings as E
from tests.conftest import EARNINGS_TEXT, fixture_earnings_get, fixture_earnings_text


def snap(d: str, pe: float, close: float, since: float | None, qe: str | None = "2026-09-30") -> E.Snapshot:
    return E.Snapshot(report_date=d, source_url="u", fetched_at_utc="t", fwd_pe=pe, pe_5y=19.8, pe_10y=19.1,
                      index_close=close, fwd_eps_implied=close / pe, since_qe_pct=since, qe_date=qe,
                      q_label="Q4 2026 추정", q_growth=29.5, surprise_q="Q3 2026", surprise_pos_pct=85,
                      guid_q="Q4 2026", guid_neg=52, guid_pos=56)


def test_parse_real_excerpt():
    s = E.parse_report(EARNINGS_TEXT, "url", "t")
    assert s.report_date == "2026-12-04"
    assert (s.fwd_pe, s.pe_5y, s.pe_10y) == (17.5, 19.7, 19.1)
    assert s.index_close == 7405.98
    assert s.since_qe_pct == 4.8 and s.qe_date == "2026-09-30"
    assert s.q_label == "Q4 2026 추정" and s.q_growth == 29.5
    assert (s.surprise_q, s.surprise_pos_pct) == ("Q3 2026", 85.0)
    assert (s.guid_neg, s.guid_pos) == (52, 56)
    assert s.fwd_eps_implied == pytest.approx(7405.98 / 17.5)


def test_parse_blended_and_unrelated_five_year_average():
    # a '5-year average of 78%' for surprises must not be taken as the P/E average; 'blended' is labelled
    text = ("November 20, 2026 The 5-year average of 78% and above the 10-year average of 75%. "
            "For Q3 2026, the blended (year-over-year) earnings growth rate for the S&P 500 is 32.9%. "
            "The forward 12-month P/E ratio for the S&P 500 is 17.1. This P/E ratio is below the 5-year average "
            "of 19.8 and below the\n10-year average of 19.1.")
    s = E.parse_report(text, "u", "t")
    assert (s.pe_5y, s.pe_10y) == (19.8, 19.1)
    assert s.q_label == "Q3 2026 실적·추정 혼합" and s.q_growth == 32.9


def test_parse_rejects_text_without_pe():
    with pytest.raises(E.EarningsError):
        E.parse_report("December 4, 2026 nothing here", "u", "t")


def test_eps_change_chains_since_quarter_end():
    hist = [snap("2026-11-06", 17.0, 7000, 3.0), snap("2026-11-13", 17.1, 7100, 3.5),
            snap("2026-11-20", 17.1, 7175.83, 4.4), snap("2026-12-04", 17.5, 7405.98, 4.8)]
    v, note = E.eps_change_4w(hist)
    assert v == pytest.approx((1.048 / 1.030 - 1) * 100)
    assert "2026-11-06 대비" in note and "분기말" in note


def test_eps_change_falls_back_to_implied_eps_across_quarters():
    hist = [snap("2026-11-06", 17.0, 7000, 3.0, qe="2026-09-30"), snap("2026-12-04", 17.5, 7400, 0.2, qe="2026-12-31")]
    v, note = E.eps_change_4w(hist)
    assert v == pytest.approx((7400 / 17.5) / (7000 / 17.0) * 100 - 100)
    assert "역산" in note


def test_eps_change_needs_four_weeks_of_history():
    v, note = E.eps_change_4w([snap("2026-11-27", 17.4, 7300, 4.6), snap("2026-12-04", 17.5, 7405.98, 4.8)])
    assert v is None and note == "산출 불가(이력 2주)"


def test_build_anchors_offline_with_history(tmp_path):
    db = tmp_path / "e.sqlite"
    rows = E.backfill([date(2026, 11, 6), date(2026, 11, 13), date(2026, 11, 20), date(2026, 11, 26)], db,
                      get=fixture_earnings_get, text_of=fixture_earnings_text)
    assert [r["status"] for r in rows] == ["ok", "ok", "ok", "not_found"]  # 11-26 is a Thursday: no edition
    anchors, entry = E.build_earnings_anchors(date(2026, 12, 5), db, get=fixture_earnings_get, real10y=2.0,
                                              text_of=fixture_earnings_text)
    a = {x.anchor_id: x for x in anchors}
    assert entry["status"] == "ok" and entry["report_date"] == "2026-12-04" and entry["history_weeks"] == 4
    assert a["fwd_pe"].display == "17.5배" and a["fwd_pe"].freshness == "fresh"
    assert a["fwd_pe"].source_name == "FactSet Earnings Insight" and a["fwd_pe"].released_at == "2026-12-04"
    assert a["fwd_eps"].display == "$423.20"
    assert a["fwd_eps_chg_4w_pct"].display == "0.0%"  # same fixture numbers every week; zero carries no sign
    assert a["erp_proxy"].value == pytest.approx(100 / 17.5 - 2.0)
    assert a["guidance_neg"].display == "52개"


def test_failure_keeps_run_alive_and_marks_unavailable(tmp_path):
    def broken(url):
        raise OSError("network down")
    anchors, entry = E.build_earnings_anchors(date(2026, 12, 5), tmp_path / "e.sqlite", get=broken)
    assert entry["status"] == "failed" and "network down" in entry["error"]
    assert all(a.freshness == "unavailable" and a.display == "산출 불가" for a in anchors)


def test_damaged_pdf_is_reported_not_raised(tmp_path):
    anchors, entry = E.build_earnings_anchors(date(2026, 12, 5), tmp_path / "e.sqlite",
                                              get=lambda url: b"%PDF-broken" if "120426" in url else None)
    assert entry["status"] == "failed" and "PDF unreadable" in entry["error"]


def test_stale_history_is_marked(tmp_path):
    db = tmp_path / "e.sqlite"
    E.backfill([date(2026, 11, 20)], db, get=fixture_earnings_get, text_of=fixture_earnings_text)
    anchors, _ = E.build_earnings_anchors(date(2026, 12, 5), db, get=lambda url: None)
    a = {x.anchor_id: x for x in anchors}
    assert a["fwd_pe"].obs_date == "2026-11-20" and a["fwd_pe"].freshness == "stale"


def test_newer_edition_than_asof_is_skipped():
    # a file whose report date is after the run date must not leak into a back-dated run
    def get(url):
        return b"%PDF 120426" if "EarningsInsight_120326.pdf" in url else None
    with pytest.raises(E.EarningsError):
        E.fetch_latest(date(2026, 12, 3), get, text_of=fixture_earnings_text)


def test_parse_ignores_twelve_month_target_closing_price():
    # Dec 11 2026 edition: the year-ahead topic says analysts predict 'a closing price of 9,045.40 in 12 months'
    # before the real index close appears; that target must not be read as the index close.
    text = ("December 11, 2026 Industry analysts have historically overestimated the closing price of the index. "
            "Industry analysts in aggregate predict the S&P 500 will have a closing price of 9,045.40 in 12 months. "
            "On December 10, the bottom-up target price for the S&P 500 was 9,045.40, which was 28.4% above "
            "the closing price of 7,046.57. The forward 12-month P/E ratio for the S&P 500 is 16.6.")
    s = E.parse_report(text, "u", "t")
    assert s.index_close == 7046.57
    assert s.fwd_eps_implied == pytest.approx(7046.57 / 16.6)


def test_parse_rejects_close_equal_to_target():
    text = ("December 11, 2026 The bottom-up target price for the S&P 500 is 9,045.40. Analysts see a closing "
            "price of 9,045.40 next year. The forward 12-month P/E ratio for the S&P 500 is 16.6.")
    s = E.parse_report(text, "u", "t")
    assert s.index_close is None and s.fwd_eps_implied is None


def test_implausible_eps_jump_is_flagged():
    prev = [snap("2026-12-04", 17.5, 7405.98, 4.8)]
    bad = snap("2026-12-11", 16.6, 9045.40, 5.1)
    good = snap("2026-12-11", 16.6, 7046.57, 5.1)
    assert E.implausible_eps_jump(prev, bad)
    assert E.implausible_eps_jump(prev, good) is None
