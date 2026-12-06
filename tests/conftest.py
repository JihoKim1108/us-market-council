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
def anchors(tmp_path_factory):
    from council.data.earnings import add_earnings_anchors
    a, _ = build_anchors(ASOF, fixture_fetcher)
    a, _ = add_earnings_anchors(a, ASOF, tmp_path_factory.mktemp("earn") / "e.sqlite",
                                get=fixture_earnings_get, text_of=fixture_earnings_text)
    return a


@pytest.fixture(scope="session")
def amap(anchors):
    return {a.anchor_id: a for a in anchors}


EARNINGS_TEXT = (FIXTURES / "earnings" / "ei_120426.txt").read_text()


def fixture_earnings_get(url: str):
    """Offline FactSet getter for tests: every Friday edition 'exists' and carries the fixture numbers
    (re-dated to that Friday by fixture_earnings_text). Test fixture only — never published."""
    import re as _re
    from datetime import datetime as _dt
    m = _re.search(r"EarningsInsight_(\d{6})\.pdf$", url)
    if not m or _dt.strptime(m.group(1), "%m%d%y").weekday() != 4:
        return None
    return b"%PDF " + m.group(1).encode()


def fixture_earnings_text(data: bytes) -> str:
    from datetime import datetime as _dt
    d = _dt.strptime(data.decode()[5:], "%m%d%y")
    return EARNINGS_TEXT.replace("December 4, 2026", f"{d:%B} {d.day}, {d.year}")
