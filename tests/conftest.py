from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from council.data.anchors import build_anchors
from council.data.fred import series_from_csv_text

FIXTURES = Path(__file__).parent / "fixtures"
FRED_DIR = FIXTURES / "fred"
ASOF = date(2026, 11, 28)


def fixture_fetcher(fid: str):
    return series_from_csv_text(fid, (FRED_DIR / f"{fid}.csv").read_text(), "2026-11-28T14:00:00Z")


@pytest.fixture(scope="session")
def anchors():
    a, _ = build_anchors(ASOF, fixture_fetcher)
    return a


@pytest.fixture(scope="session")
def amap(anchors):
    return {a.anchor_id: a for a in anchors}
