"""D-033: conclusion-first page, folded conditions, debate page. Uses the committed runs (no LLM)."""
import json
import re

import pytest

from council.site import brief
from council.site.build import DEBATE_LINKS, build_site, check_site
from council.store import RunStore
from council.config import resolve

RUN = "2026-12-24"


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("layout")
    out = tmp / "site"
    build_site(RunStore(resolve("data/runs"), tmp / "db.sqlite"), out)
    d = out / "runs" / RUN
    return {"out": out, "html": (d / "index.html").read_text(), "debate": (d / "debate.html").read_text(),
            "record": (d / "record.html").read_text(), "data_page": (d / "data.html").read_text(),
            "data": {n: json.loads((resolve("data/runs") / RUN / f"{n}.json").read_text())
                     for n in ("cio", "r1", "r2", "r3", "falsifier_check", "scorecard", "anchors")}}


def test_published_runs_pass_the_site_check(site):
    assert check_site(site["out"]) == []


def test_first_screen_has_conclusion_changes_views_and_three_conditions(site):
    head = site["html"].split('id="report-head"')[1].split('id="sec-calendar"')[0]
    cio = site["data"]["cio"]["output"]
    assert cio["regime_label_ko"] in head and cio["one_line_summary_ko"] in head
    text = re.sub(r"<[^>]+>", "", head)
    for s in ("단기채·현금 단기: 확대 → 중립", "하이일드 신용 단기: 축소 → 중립", "달러 중기: 중립 → 판단 보류"):
        assert s in text
    assert head.count('<th scope="row">') == 5 and head.split('class="us-next"')[1].split("</ul>")[0].count("<li>") == 3
    assert head.count('class="us-seat-name"') == 7                       # every member is on the first page
    assert head.index('id="sec-wow"') < head.index('id="sec-glance"')
    assert "직전 회차(12/12, 12일 전) 대비" in text and "지난주 대비" not in text


def test_only_met_and_near_conditions_come_first_and_none_is_lost(site):
    fc = site["data"]["falsifier_check"]
    sec = site["record"].split('id="sec-falsifier-check"')[1].split('id="sec-scorecard"')[0]
    first, rest = sec.split("<details", 1)
    assert first.count(">충족</span>") == 2 and "82개 가운데 2개 충족" in site["record"]
    assert rest.count("<b>충족</b>") == 2 and rest.count("<b>충족</b>") + rest.count("<b>미충족</b>") == len(fc["items"])


def test_scorecard_is_one_line_until_something_is_scored(site):
    sec = site["record"].split('id="sec-scorecard"')[1].split('id="sec-rounds"')[0]
    assert "첫 채점 예정일 12/26, 대기 174건" in sec and "<table" not in sec
    r = {"n": 4, "hits": 3, "rate": 0.75}
    sc = {"scored": [1], "by_owner": {"cio": {"short": r, "mid": {"n": 0, "hits": 0, "rate": None}}},
          "baselines": {"always_neutral": {"short": {"n": 4, "hits": 2, "rate": 0.5}, "mid": {}}}}
    rows = brief.score_vm(sc, None)["rows"]
    assert (rows[0]["cio"], rows[0]["neutral"], rows[1]["cio"]) == ("75% (3/4)", "50% (2/4)", "채점 전")


def test_before_after_debate_comparison_uses_only_stored_runs(site):
    sec = re.sub(r"<[^>]+>", " ", site["record"].split('id="sec-rounds"')[1].split("</section>")[0])
    assert "4개 회차에서 토론 전후로 모두 낸 판단 195건 가운데 토론 뒤 바뀐 것은 11건입니다" in sec
    assert "아직 채점되지 않았습니다(가장 이른 예정일 1/9)" in sec and "참고용" not in sec
    first = (site["out"] / "runs" / "2026-11-28" / "record.html").read_text().split('id="sec-rounds"')[1].split("</section>")[0]
    assert "1개 회차에서" in first and "바뀐 것은 3건" in first      # an old issue never counts later issues
    assert 'id="m-rounds"' in (site["out"] / "methodology.html").read_text()


def test_debate_moved_without_losing_text_or_old_anchors(site):
    main, deb = site["html"], site["debate"]
    for i, _ in DEBATE_LINKS:
        assert f'id="{i}" href="debate.html#{i}"' in main and f'<section id="{i}"' in deb
    plain = re.sub(r"\s+", " ", deb).replace("−", "-")
    import html
    plain = html.unescape(plain)
    for a, o in site["data"]["r1"]["outputs"].items():
        assert f'id="agent-{a}"' in deb and f'id="agent-{a}"' not in main
        for c in o["claims"]:
            assert re.sub(r"\s+", " ", c["text_ko"]).replace("−", "-") in plain
    latest = max(p.name for p in (site["out"] / "runs").iterdir())
    assert f'href="runs/{latest}/debate.html"' in (site["out"] / "index.html").read_text()


def test_titles_have_no_circled_numbers_and_nav_is_short(site):
    for p in site["out"].rglob("*.html"):
        assert not re.search("[①-⑳]", p.read_text()), p
    for page in (site["record"], site["data_page"], site["debate"]):
        nav = page.split('class="ru-subnav"')[1].split("</nav>")[0]
        links = re.findall(r'href="#([^"]+)"', nav)
        assert 0 < len(links) <= 6 and all(f'id="{i}"' in page for i in links)


def test_published_pages_have_no_raw_errors(site):
    for p in site["out"].rglob("*.html"):
        t = p.read_text()
        assert not re.search(r"Traceback|ConnectionResetError|계산 필요|\{\{|\{%", t), p


def test_near_rule():
    near = brief.near_table()
    assert brief.closeness("vix", 20, 17.35, near) < 1 < brief.closeness("vix", 25, 17.35, near)
    assert brief.closeness("vix", 20, None, near) is None and brief.closeness("no_such", 1, 1, near) is None


def test_hub_card_fields(site):
    d = json.loads((site["out"] / "latest.json").read_text())
    if d["date"] == RUN:
        assert d["headline"] == site["data"]["cio"]["output"]["regime_label_ko"] and len(d["facts"]) == 2
        assert d["change"] == "단기채·현금 단기 확대 → 중립 외 2건"


def test_methodology_matches_the_code(site):
    t = (site["out"] / "methodology.html").read_text()
    limits = t.split('id="m-limits"')[1]
    assert "선행 PER" not in limits and "S&amp;P 500의 선행 P/E와" in t and "EPS 컨센서스 추정치" not in limits
    assert 'id="m-near"' in t


def test_gap_text_is_rounded_and_unsigned():
    amap = {"usd_broad": {"value": 125.8799, "decimals": 2, "unit": "index", "anchor_id": "usd_broad"},
            "x": {"value": -5.62, "decimals": 1, "unit": "%", "anchor_id": "x"}}
    assert brief._gap_text("usd_broad", 128, amap) == "2.12" and brief._gap_text("x", -4, amap) == "1.6%p"


def test_moved_sections_keep_their_old_anchor(site):
    from council.site.build import MOVED
    pages = {"debate.html": site["debate"], "record.html": site["record"], "data.html": site["data_page"]}
    for page, links in MOVED.items():
        for i, _ in links:
            assert f'id="{i}" href="{page}#{i}"' in site["html"] and f'id="{i}"' in pages[page]


def test_plain_text_is_used_and_its_numbers_match_the_anchors(site):
    from council.schemas import Anchor
    from council.site.brief import plain_vm
    from council.validate import NumberValidator
    d = resolve("data/runs") / "2026-12-26"
    p = json.loads((d / "plain.json").read_text())
    page = (site["out"] / "runs" / "2026-12-26" / "index.html").read_text()
    assert p["headline_ko"] in page and p["question_ko"] in page and len(p["reasons"]) == 3
    anchors = [Anchor.model_validate(a) for a in json.loads((d / "anchors.json").read_text())["anchors"]]
    p.pop("note")
    assert NumberValidator(anchors).check(p).violations == []
    cio = site["data"]["cio"]["output"]                                  # a run without plain text falls back to the CIO's own
    vm = plain_vm(cio, None, site["data"]["r1"]["outputs"], {})
    assert vm["headline"] == cio["regime_label_ko"] and all(s["text"] for s in vm["debate"]["sides"])
