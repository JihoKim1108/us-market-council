from datetime import date

import pytest

from council.data.anchors import build_anchors, business_days_between, freshness, period_end
from council.data.fred import FredError, parse_csv
from tests.conftest import ASOF, FIXTURES, FRED_DIR, fixture_fetcher


def test_parse_observation_date_header():
    obs = parse_csv((FRED_DIR / "DGS10.csv").read_text())
    assert obs[-1] == (date(2026, 11, 25), 4.85)


def test_parse_DATE_header_variant():
    obs = parse_csv((FIXTURES / "fred_variants" / "CPIAUCSL_DATE_header.csv").read_text())
    assert obs[-1] == (date(2026, 10, 1), 337.476)


def test_missing_values_dot_and_empty():
    text = "observation_date,X\n2026-01-01,1.5\n2026-01-02,.\n2026-01-03,\n2026-01-04,2\n"
    assert parse_csv(text) == [(date(2026, 1, 1), 1.5), (date(2026, 1, 2), None),
                               (date(2026, 1, 3), None), (date(2026, 1, 4), 2.0)]


def test_real_fixture_contains_missing_values():
    # T10Y2Y real response has an empty value on the 2026-11-26 holiday
    obs = dict(parse_csv((FRED_DIR / "T10Y2Y.csv").read_text()))
    assert obs[date(2026, 11, 26)] is None


def test_cpi_2025_10_gap_is_missing_in_real_data():
    obs = dict(parse_csv((FRED_DIR / "CPIAUCSL.csv").read_text()))
    assert obs.get(date(2025, 10, 1)) is None


def test_bad_header_raises():
    with pytest.raises(FredError):
        parse_csv("foo,bar\n1,2\n")


def test_yoy_unavailable_when_base_month_missing(amap):
    a = amap["cpi_yoy"]
    assert a.value is None and a.display == "산출 불가" and a.freshness == "unavailable"
    assert "2025-10" in a.note_ko


def test_mom_and_pce_yoy_computed(amap):
    # 337.476 / 336.298 - 1 = 0.3503%
    assert amap["cpi_mom"].value == pytest.approx(0.3503, abs=1e-3)
    assert amap["core_pce_yoy"].value is not None


def test_bp_changes(amap):
    # DGS10 4.85 on 11-25 vs 5.07 on 11-18 -> -22bp
    assert amap["ust10y_chg_1w_bp"].value == pytest.approx(-22.0, abs=0.01)
    assert amap["ust10y_chg_1w_bp"].display == "−22bp"


def test_claims_4wk_average(amap):
    assert amap["claims"].value == 189000
    assert amap["claims_4wk"].display.endswith("건")


def test_fed_last_change_note(amap):
    assert amap["fed_upper"].value == 4.0
    assert "최근 변경일" in amap["fed_upper"].note_ko


def test_sp500_52w_high(amap):
    assert amap["sp500_from_52w_high_pct"].value < 0


def test_every_anchor_has_required_fields(anchors):
    for a in anchors:
        prefix = ("https://fred.stlouisfed.org/series/" if a.source_name == "FRED"
                  else "https://advantage.factset.com/")
        assert a.source_url.startswith(prefix)
        assert a.fetched_at_utc
        if a.value is not None:
            assert a.obs_date and a.freshness in ("fresh", "stale")


def test_freshness_rules():
    assert period_end(date(2026, 10, 1), "monthly") == date(2026, 10, 31)
    assert period_end(date(2026, 7, 1), "quarterly") == date(2026, 9, 30)
    assert freshness(date(2026, 10, 1), "monthly", ASOF) == "fresh"
    assert freshness(date(2026, 8, 1), "monthly", ASOF) == "stale"
    assert business_days_between(date(2026, 11, 20), date(2026, 11, 28)) == 5
    assert freshness(date(2026, 11, 20), "daily", ASOF) == "fresh"
    assert freshness(date(2026, 11, 13), "daily", ASOF) == "stale"


def test_failed_series_does_not_abort():
    def flaky(fid):
        if fid == "VIXCLS":
            raise FredError("injected failure")
        return fixture_fetcher(fid)

    anchors, log = build_anchors(ASOF, flaky)
    m = {a.anchor_id: a for a in anchors}
    assert m["vix"].value is None and m["vix"].freshness == "unavailable"
    assert m["ust10y"].value == 4.85
    assert [e for e in log if e["status"] == "failed"][0]["fred_id"] == "VIXCLS"


def test_hy_oas_and_vix_changes(amap):
    # BAMLH0A0HYM2 and VIXCLS real fixtures: changes are code-derived and signed
    assert amap["hy_oas_chg_1w_bp"].unit == "bp" and amap["hy_oas_chg_1w_bp"].value is not None
    assert amap["vix_chg_1w"].unit == "pt" and amap["vix_chg_1w"].display[0] in "+−"
