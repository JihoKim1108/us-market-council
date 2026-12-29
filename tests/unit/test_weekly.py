"""주간 보고서(사실만), 위원회 해석, 경제지표 자료. 네트워크 없이 돈다."""
from __future__ import annotations

import json
import re
from datetime import date, timedelta

import pytest

from council.config import agent_ids
from council.data.fred import FredError, Series
from council.llm.mock import MockBackend
from council.schemas import WeeklyText
from council.validate import NumberValidator
from council.weekly import indicators, page, report, views
from tests.conftest import fixture_earnings_get, fixture_earnings_text

END = date(2026, 12, 24)
MONTHLY = {"PCEPILFE", "CPILFESL", "CPIAUCSL", "CES0500000003", "PAYEMS", "UNRATE", "RSAFS", "INDPRO", "HOUST", "UMCSENT", "M2SL", "USREC"}


def fake(fid: str) -> Series:
    """날짜만 진짜 같은 합성 자료."""
    base, obs = 100.0 + sum(map(ord, fid)) % 40, []
    if fid in MONTHLY or fid == "A191RL1Q225SBEA":
        y, m = 2012, 1
        while (y, m) <= (2026, 11):
            if fid != "A191RL1Q225SBEA" or m in (1, 4, 7) or (m == 10 and y < 2026):
                obs.append((date(y, m, 1), float(y == 2020 and m in (3, 4)) if fid == "USREC" else base + len(obs) * 0.3))
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    else:
        d = date(2016, 1, 1)
        while d <= END:
            if d.weekday() < 5:
                obs.append((d, round(3 + (d.toordinal() % 97) / 40, 2)))
            d += timedelta(days=1)
    return Series(fid, obs, "2026-12-26T00:00:00Z", "https://fred.stlouisfed.org/series/" + fid)


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    t = tmp_path_factory.mktemp("wk")
    kw = {"get": fixture_earnings_get, "text_of": fixture_earnings_text}
    doc = report.run("2026-12-26", "mock", folder=t / "r", backend=MockBackend(), fetcher=fake, ind_path=t / "i.json", earnings_kw=kw, db_path=t / "c.sqlite")
    v = views.run("2026-12-26", "mock", folder=t / "v", reports=t / "r", backend=MockBackend())
    return t, doc, v


def test_every_chart_set_points_at_a_series():
    ids = {s[0] for s in indicators.SPEC}
    assert all(set(p["ids"]) <= ids for s in indicators.SETS for p in s["panels"])
    assert [p["ids"] for p in indicators.SETS[0]["panels"]] == [["sp500"], ["ust10y", "real10y"]]
    assert all(set(i) <= ids for _, i in [(t, [x for x in r if x != "pe"]) for t, r in report.SECTIONS.values()])


def test_week_change_uses_the_series_own_last_day():
    """유가처럼 늦게 나오는 자료도 자기 마지막 날에서 7일 전과 비교한다."""
    d = indicators.collect(date(2026, 12, 26), lambda f: Series(f, [o for o in fake(f).observations if o[0] <= date(2026, 12, 22)], "x", "u") if f == "DCOILWTICO" else fake(f))
    s = next(x for x in d["series"] if x["id"] == "wti")
    raw = dict(fake("DCOILWTICO").observations)
    assert s["obs"] == "2026-12-22" and s["wk"] == raw[date(2026, 12, 15)] and s["v"][-1] == raw[date(2026, 12, 22)]
    assert d["recess"] == [["2020-03-01", "2020-05-01"]]


def test_latest_value_and_change_share_one_date():
    """S&P 500보다 며칠 더 나온 지표도 표에서는 같은 날까지만 쓴다."""
    late = date(2026, 12, 21)
    d = indicators.collect(date(2026, 12, 26), lambda f: Series(f, [o for o in fake(f).observations if o[0] <= late], "x", "u") if f == "SP500" else fake(f))
    raw = dict(fake("NASDAQCOM").observations)
    s = next(x for x in d["series"] if x["id"] == "nasdaq")
    assert d["end"] == s["obs"] == "2026-12-21" and s["v"][-1] == raw[late] and s["wk"] == raw[date(2026, 12, 14)]


def test_missing_month_is_a_gap_not_a_guess():
    s = [(date(2025, 9, 1), 100.0), (date(2025, 11, 1), 101.0), (date(2026, 10, 1), 103.0), (date(2026, 11, 1), 104.0)]
    assert [d for d, _ in indicators._transform(s, "yoy")] == [date(2026, 11, 1)]


def test_no_report_without_core_series(tmp_path):
    def broken(f):
        if f == "SP500":
            raise FredError("down")
        return fake(f)
    with pytest.raises(FredError):
        indicators.refresh(date(2026, 12, 26), broken, tmp_path / "x", tmp_path / "i.json")
    assert not (tmp_path / "i.json").exists()


def test_report_numbers_all_come_from_the_table(made):
    t, doc, _ = made
    assert doc["ai"] and doc["status"] == "ok" and set(doc["rows"]) == set(report.SECTIONS)
    nv = NumberValidator(report._anchors(doc["rows"], doc["data_end"]))
    assert nv.check(doc["text"]).ok and not nv.check({"x_ko": "S&P 500은 98,765.43입니다."}).ok
    assert nv.check_text(f"일자리는 {next(r for r in doc['rows']['growth'] if r['id'] == 'payrolls')['now']}입니다.").ok


def test_opinions_are_rejected():
    base = {"headline_ko": "주가가 올랐습니다", "lead_ko": "가", "points_ko": ["가", "나", "다"], "rates_ko": "가", "growth_ko": "가", "earnings_ko": "가", "credit_ko": "가"}
    assert report.opinion_problems(WeeklyText(**base)) == []
    for bad in ("주식에 유리한 환경입니다.", "비중을 늘릴 때입니다.", "금리는 더 오를 것으로 보입니다. 상승이 예상됩니다."):
        assert report.opinion_problems(WeeklyText(**{**base, "rates_ko": bad})), bad


def test_unverified_section_falls_back_to_code_text(tmp_path):
    class Liar(MockBackend):
        def _weekly_report(self, meta):
            return {**super()._weekly_report(meta), "credit_ko": "유가는 배럴당 $987.6입니다."}
    kw = {"get": fixture_earnings_get, "text_of": fixture_earnings_text}
    doc = report.run("2026-12-26", "mock", folder=tmp_path, backend=Liar(), fetcher=fake, ind_path=tmp_path / "i.json", earnings_kw=kw, db_path=tmp_path / "c.sqlite")
    assert "987" not in json.dumps(doc["text"]) and doc["text"]["credit_ko"] == report.code_text(doc["rows"])["credit_ko"]


def test_members_read_the_same_report(made):
    _, doc, v = made
    assert set(v["members"]) == set(agent_ids()) and v["note"] and v["status"] == "ok"
    txt = report.report_text(doc)
    assert doc["text"]["headline_ko"] in txt and all(r["label"] in txt for rs in doc["rows"].values() for r in rs)
    vm = page.views_vm(v)
    assert len(vm["members"]) == 7 and [m["tone"] for m in vm["members"]] == sorted((m["tone"] for m in vm["members"]), key=["긍정", "중립", "경계"].index)


def test_fund_members_get_the_report(made, tmp_path, monkeypatch):
    from council.fund import engine
    from council.data.earnings import add_earnings_anchors
    _, doc, v = made
    seen = []
    add_earnings_anchors([], date(2026, 11, 28), tmp_path / "c.sqlite", get=fixture_earnings_get, text_of=fixture_earnings_text)      # 4주 전 자료

    class Spy(MockBackend):
        def raw_call(self, system, user, *a, **k):
            meta = a[-1] if a else k["meta"]
            seen.append((meta["stage"], user))
            return super().raw_call(system, user, *a, **k)
    d = engine.run("2026-12-26", "mock", folder=tmp_path, backend=Spy(), fetcher=fake, refresh_history=False, db_path=tmp_path / "c.sqlite",
                   earnings_kw={"get": fixture_earnings_get, "text_of": fixture_earnings_text}, report=doc, views=v)
    asked = [u for s, u in seen if s == "fund_member"]
    assert d["report"] == "2026-12-26" and len(asked) >= 7 and all("이번 주 보고서" in u and "네가 이번 주 보고서를 읽고 남긴 해석" in u for u in asked)
    assert not any(s == "brief" for s, _ in seen)          # 뉴스를 두 번 찾지 않는다


def test_pages(made, tmp_path):
    from council.site.build import build_site, check_site
    from council.config import resolve
    from council.store import RunStore
    t, _, _ = made
    out = tmp_path / "site"
    build_site(RunStore(tmp_path / "runs", tmp_path / "x.sqlite"), out, resolve("data/fund"), page.load(t / "r", t / "v", t / "i.json"))
    pages = {p.relative_to(out).as_posix(): p.read_text(encoding="utf-8") for p in out.rglob("*.html")}
    assert {"index.html", "explore.html", "council.html", "w/2026-12-26.html", "history.html"} <= set(pages)
    idx = pages["index.html"]
    assert "테스트 데이터" in idx and 'id="sec-mix"' in idx and 'href="council.html#sec-mix"' in idx
    assert "본인의 실제 견해가 아닙니다" in pages["council.html"] and pages["council.html"].count('id="v-') == 7
    for n in ("index.html", "explore.html", "council.html", "history.html"):
        nav = pages[n].split('class="ru-bar"')[1].split("</nav>")[0]
        assert nav.count('aria-current="page"') == 1 and all(f'id="{i}"' in pages[n] for i in re.findall(r'href="#([^"]+)"', nav)), n
    assert [p for p in check_site(out) if "index.html" in p or "council" in p or "w/" in p] == []
    d = json.loads((out / "latest.json").read_text())
    assert "mock" in d["title"] and len(d["facts"]) == 2
