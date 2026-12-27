"""Rendered-page checks for revision v2 (RV-04, 05, 06, 07, 08, 12, 13, 14, 16, 18) on a mock run."""
from __future__ import annotations

import json
import re
from html.parser import HTMLParser

import pytest

from council import debate
from council.llm.mock import MockBackend
from council.site.build import ORDER_IDS, build_site, check_site
from council.store import RunStore
from tests.conftest import fixture_earnings_get, fixture_earnings_text, fixture_fetcher
from tests.unit.test_numfmt import unformatted_hits
from council.validate import HEDGE_RE

DATE = "2026-11-28"


class Visible(HTMLParser):
    """Visible text per top-level section id (script/style/sr-only tables excluded)."""
    SKIP = {"script", "style"}

    def __init__(self):
        super().__init__()
        self.stack: list[tuple[str, str | None, bool]] = []
        self.by_section: dict[str, list[str]] = {}
        self.all: list[str] = []
    VOID = {"br", "img", "meta", "link", "input", "hr", "circle", "line", "path", "source"}

    def handle_starttag(self, tag, attrs):
        if tag in self.VOID:
            return
        a = dict(attrs)
        hidden = tag in self.SKIP or "ru-sr" in (a.get("class") or "") or (self.stack and self.stack[-1][2])
        self.stack.append((tag, a.get("id"), bool(hidden)))

    def handle_endtag(self, tag):
        for k in range(len(self.stack) - 1, -1, -1):
            if self.stack[k][0] == tag:
                del self.stack[k:]
                break

    def handle_data(self, data):
        if not data.strip() or (self.stack and self.stack[-1][2]):
            return
        self.all.append(data)
        for _, i, _h in self.stack:
            if i and i.startswith("sec-"):
                self.by_section.setdefault(i, []).append(data)


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("v2")
    store = RunStore(tmp / "runs", tmp / "db.sqlite")
    debate.run(DATE, "mock", backend=MockBackend(), fetcher=fixture_fetcher, store=store,
               earnings_get=fixture_earnings_get, earnings_text=fixture_earnings_text)
    out = tmp / "site"
    build_site(store, out)
    html = (out / "index.html").read_text()
    v = Visible()
    for name in ("index", "record", "data"):
        v.feed((out / "runs" / DATE / f"{name}.html").read_text())
    return {"out": out, "html": html, "vis": v, "store": store}


def test_structure_and_order(site):
    assert check_site(site["out"]) == []
    pos = [site["html"].index(f'id="{i}"') for i in ORDER_IDS]
    assert pos == sorted(pos)                                            # RV-12


def test_no_unverified_marks_anywhere(site):                             # RV-04
    for p in site["out"].rglob("*.html"):
        assert "미검증" not in p.read_text(), p


def test_numbers_are_formatted(site):                                    # RV-05
    text = " ".join(site["vis"].all)
    store = site["store"]
    displays = {a["display"] for a in store.load(DATE, "anchors.json")["anchors"]}
    # an anchor's own display at its configured precision (e.g. sentiment index 48.0) is formatted by definition
    hits = [h for h in unformatted_hits(text) if not any(h in d for d in displays)]
    assert hits == []


def test_four_charts_with_data(site):                                    # RV-13
    charts = re.findall(r'<figure class="ru-chart" id="(chart-[a-z]+)">(.*?)</figure>', (site["out"] / "runs" / DATE / "data.html").read_text(), re.S)
    assert [c[0] for c in charts] == ["chart-rates", "chart-risk", "chart-equity", "chart-policy"]
    for cid, body in charts:
        assert re.search(r'<path class="s1" d="M[\d.]+,[\d.]+ L', body), cid
        assert "자료:" in body and "<title" in body and "<desc" in body and 'class="ru-sr"' in body


def test_calendar_and_scenarios_rendered(site):                          # RV-06, RV-07
    sec = " ".join(site["vis"].by_section["sec-calendar"])
    assert "미국 고용보고서 2026년 11월분" in sec and "12/4(금) 22:30 KST" in sec
    assert "결과 A" in sec and "결과 B" in sec


def test_earnings_section(site):                                         # RV-08
    sec = " ".join(site["vis"].by_section["sec-earnings"])
    assert "17.5배" in sec and "대용치" in sec and "FactSet Earnings Insight" in sec


def test_style_limits_per_section(site):                                 # RV-14
    for sid, parts in site["vis"].by_section.items():
        t = " ".join(parts)
        if sid in ("sec-appendix", "sec-limits"):
            continue
        assert t.count("가설") <= 1, sid


def test_shared_design_system_markup(site):                              # RV-16
    h = site["html"]
    assert 'class="ru-site" id="site-header"' in h and 'class="ru-footer" id="site-footer"' in h
    assert 'href="vendor/research-ui/v2/tokens.css"' in h and (site["out"] / "vendor/research-ui/v2/ui.js").exists()
    assert 'aria-current="page">미국</a>' in h.replace('" data-s="us" aria-current="page">', '" aria-current="page">')


def test_latest_json_for_hub(site):                                      # RV-18
    d = json.loads((site["out"] / "latest.json").read_text())
    assert d["date"] == DATE and d["url"].endswith("/us-market-council/") and d["title"]
    assert "mock" in d["title"]                                          # mock runs never look real
