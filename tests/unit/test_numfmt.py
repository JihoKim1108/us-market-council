"""RV-05: one formatter for every number on the site."""
import json
import re

import pytest

from council.numfmt import (MINUS, fmt_distance, fmt_pct_rate, fmt_plain, fmt_score, fmt_threshold, fmt_value,
                            is_change_anchor)
from tests.conftest import FIXTURES

SNAP = json.loads((FIXTURES / "format_snapshot.json").read_text(encoding="utf-8"))

# raw float reprs / ungrouped thousands / ASCII minus before a digit: never on a page
UNFORMATTED = [
    re.compile(r"(?<![\d.,])\d+\.0(?![\d%A-Za-z가-힣])"),   # 240000.0, -2.0 (bare, no unit)
    re.compile(r"(?<![\d.,\-/A-Za-z])\d{5,}(?:\.\d+)?(?![\d\-/A-Za-z])"),  # 240000 without separators (not inside a hex commit id)
    re.compile(r"(?<![\w\-])-\d"),                            # ASCII hyphen as minus sign
]


def unformatted_hits(text: str) -> list[str]:
    return [m.group(0) for rx in UNFORMATTED for m in rx.finditer(text)]


def test_anchor_format_snapshot(anchors):
    got = {a.anchor_id: {"display": a.display, "thr": fmt_threshold(a.value, a) if a.value is not None else None}
           for a in anchors}
    assert got == SNAP


@pytest.mark.parametrize("value,unit,dec,signed,want", [
    (240000.0, "건", 0, False, "240,000건"),
    (-2.0, "%", 1, True, f"{MINUS}2.0%"),
    (-2.0, "%", 1, False, f"{MINUS}2.0%"),
    (12.4, "bp", 0, True, "+12bp"),
    (0.25, "%p", 2, False, "0.25%p"),
    (165, "천 명", 0, True, "+165천 명"),
    (-3.2, "달러/배럴", 2, True, f"{MINUS}$3.20"),
    (82.237, "달러/배럴", 2, False, "$82.24"),
    (7182.78, "pt", 2, False, "7,182.78"),
    (-0.04, "%", 1, True, "0.0%"),          # no "-0.0"
    (None, "%", 1, False, "산출 불가"),
])
def test_fmt_value_rules(value, unit, dec, signed, want):
    assert fmt_value(value, unit, dec, signed) == want


def test_threshold_uses_anchor_unit_and_precision(amap):
    assert fmt_threshold(240000.0, amap["claims_4wk"]) == "240,000건"
    assert fmt_threshold(-2.0, amap["sp500_chg_4w_pct"]) == f"{MINUS}2.0%"
    assert fmt_threshold(4.125, amap["ust10y"]) == "4.125%"
    assert fmt_threshold(4.5, amap["ust10y"]) == "4.50%"
    assert fmt_threshold(30, amap["hy_oas_chg_4w_bp"]) == "+30bp"
    assert fmt_threshold(0.3, amap["core_cpi_mom"]) == "+0.3%"
    assert fmt_threshold(3.0, None) == "3"
    assert is_change_anchor("sp500_chg_1w_pct") and not is_change_anchor("sp500")


def test_distance_and_stats():
    assert fmt_distance(-0.35, {"unit": "%", "decimals": 2}) == f"{MINUS}0.35%"
    assert fmt_distance(None, None) == "-"
    assert fmt_score(0) == "0" and fmt_score(3) == "+3" and fmt_score(-0.4286) == f"{MINUS}0.43"
    assert fmt_plain(1.234) == "1.23" and fmt_pct_rate(2 / 3) == "67%"


def test_unformatted_detector():
    bad = unformatted_hits("임계값 240000.0 초과, -2.0 미만")
    assert "240000.0" in bad and any(h.startswith("-2") for h in bad)
    assert unformatted_hits("240,000건 초과, −2.0% 미만, 2026-12-05, 4.0%") == []
    assert unformatted_hits("커밋 cea663589b8e") == [] and unformatted_hits("값 663589") == ["663589"]
