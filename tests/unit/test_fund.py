"""Paper fund: procedures, ledger arithmetic, committee rules, weekly engine, pages."""
from __future__ import annotations

import json
import shutil
from datetime import date, timedelta

import pytest

from council.config import agent_ids
from council.data.fred import FredError, Series
from council.fund import backtest, book, committee, engine, history, members, page
from council.fund.history import ASSETS
from council.llm.mock import MockBackend
from tests.conftest import fixture_earnings_get, fixture_earnings_text, fixture_fetcher

C = members.cfg()
W = {"equity": 0.6, "bond": 0.2, "gold": 0.1, "cash": 0.1}


@pytest.fixture(scope="module")
def months():
    return history.load()


@pytest.fixture(scope="module")
def inputs(months):
    a = {"ust10y": 5.0, "real10y": 2.9, "breakeven10y": 2.2, "curve_10y2y": 0.2, "ust10y_chg_4w_bp": 11, "usd_broad_chg_4w_pct": 1.8, "fwd_pe": 16.9,
         "fwd_pe_10y_avg": 19.1, "fwd_eps": 425.8, "fwd_eps_chg_4w_pct": 1.0, "core_pce_yoy": 3.4, "core_cpi_mom": 0.24, "unrate_chg": -0.1, "payrolls_chg": -6,
         "claims_4wk": 184500, "sp500": 7378, "dtb3": 4.3}
    return members.Inputs(months, history.shiller(), history._fred("cpi", history.HIST_DIR), [2.0 + k / 100 for k in range(200)], [12 + k / 10 for k in range(200)], a)


# ---------------------------------------------------------------- procedures
@pytest.mark.parametrize("agent", list(members.PROCEDURES))
def test_dial_moves_weights_the_documented_way(agent, inputs):
    lo, mid, hi = (members.plan(agent, inputs, d).weights for d in (-1, 0, 1))
    up = {"dalio": hi["gold"] > mid["gold"] > lo["gold"], "marks": hi["equity"] < mid["equity"] < lo["equity"], "elerian": hi["equity"] < mid["equity"] < lo["equity"],
          "grantham": hi["equity"] >= mid["equity"] >= lo["equity"], "sonders": hi["equity"] >= lo["equity"]}
    assert up.get(agent, hi["equity"] > mid["equity"] > lo["equity"])
    assert members.plan(agent, inputs, 99).weights == hi        # the AI cannot leave the range
    for w in (lo, mid, hi):
        assert sum(w.values()) == pytest.approx(1) and min(w.values()) >= 0


def test_every_member_has_a_procedure_with_official_sources():
    p = engine.procedures()
    assert set(p) == set(agent_ids()) == set(members.PROCEDURES) == set(C["members"])
    for i in p.values():
        assert len(i["sources"]) >= 2 and all(s["url"].startswith("https://") and s["used_ko"] for s in i["sources"]) and i["ours"]


def test_implied_growth_prices_back_to_the_multiple():
    assert members.implied_growth(20, 2) > members.implied_growth(15, 2)
    assert members.implied_growth(18, 3) > members.implied_growth(18, 2)


# ---------------------------------------------------------------- history & backtest
def test_bond_return_signs():
    assert history.bond_return(4, 4) == pytest.approx(4 / 1200, abs=2e-4)
    assert history.bond_return(4, 5) < -0.07 < 0 < history.bond_return(5, 4)


def test_signal_is_traded_one_month_later():
    ms = [history.Month(f"2000-{k:02d}", 0.10, 0, 0, 0) for k in range(1, 7)]
    seen = []

    def rule(levels):
        seen.append(len(levels["equity"]))
        return {"equity": float(len(seen) >= 3), "bond": 0.0, "gold": 0.0, "cash": float(len(seen) < 3)}
    rs = dict(backtest.simulate(ms, rule, "2000-01", cost=0))
    # the rule turns to equity on March data, trades at April's average, so the first equity month is May
    assert rs["2000-04"] == 0 and rs["2000-05"] == pytest.approx(0.10)


def test_preregistered_verdict_is_reproducible(months):
    r = backtest.run_all(months)
    assert r["passed"] and r["checks"]["trend_earns_place"] and len(r["neighbours"]) == 29
    t = r["table"]
    assert t["sp500"]["전체"]["cagr"] > t["base"]["전체"]["cagr"]      # the page must keep saying this


# ---------------------------------------------------------------- ledger
def _px(days=30, up=0.01, gold=100.0):
    d0 = date(2026, 1, 5)
    ds = [d0 + timedelta(days=k) for k in range(days)]
    return book.Prices([(d, 100 * (1 + up) ** k) for k, d in enumerate(ds)], [(d, 4.0) for d in ds], [(d, 3.65) for d in ds], gold, 0.0), ds


def test_order_fills_at_the_first_close_after_the_decision():
    px, ds = _px()
    L = book.new_ledger(["x"])
    book.order(L, "x", {"equity": 1, "bond": 0, "gold": 0, "cash": 0}, ds[3].isoformat())
    book.mark(L, px, 0.001)
    a = L["accounts"]["x"]
    assert a["nav"][0] == [ds[4].isoformat(), 100.0] and a["nav"][-1][1] == pytest.approx(100 * 1.01 ** 25, rel=1e-6)


def test_no_fill_before_a_later_price_exists():
    px, ds = _px()
    L = book.new_ledger(["x"])
    book.order(L, "x", W, ds[-1].isoformat())
    book.mark(L, px, 0.001)
    assert L["accounts"]["x"]["nav"] == [] and L["accounts"]["x"]["pending"]


def test_switch_costs_and_marking_twice_changes_nothing():
    px, ds = _px(up=0.0)
    L = book.new_ledger(["x"])
    book.order(L, "x", {"equity": 1, "bond": 0, "gold": 0, "cash": 0}, ds[0].isoformat())
    early, _ = _px(days=10, up=0.0)
    book.mark(L, early, 0.001)
    book.order(L, "x", {"equity": 0, "bond": 0, "gold": 1, "cash": 0}, ds[9].isoformat())
    book.mark(L, px, 0.001)
    assert L["accounts"]["x"]["nav"][-1][1] == pytest.approx(99.8)      # full switch: sell and buy, 0.1% each
    before = json.dumps(L)
    book.mark(L, px, 0.001)
    assert json.dumps(L) == before


def test_gold_moves_once_when_a_new_month_is_published():
    px, ds = _px(days=10, up=0.0)
    L = book.new_ledger(["x"])
    book.order(L, "x", {"equity": 0, "bond": 0, "gold": 1, "cash": 0}, ds[0].isoformat())
    book.mark(L, px, 0)
    px2, _ = _px(days=12, up=0.0, gold=110.0)
    book.mark(L, px2, 0)
    book.mark(L, px2, 0)
    assert L["accounts"]["x"]["nav"][-1][1] == pytest.approx(110)


# ---------------------------------------------------------------- committee
def test_opinions_show_up_in_the_final_weights():
    ids = agent_ids()
    sh = {i: 1 / 7 for i in ids}
    base = {"equity": 0.6, "bond": 0.125, "gold": 0.075, "cash": 0.2}
    a, _ = committee.combine(base, {i: W for i in ids}, sh, C["authority"]["start"], 0, C)
    bear = {"equity": 0.3, "bond": 0.4, "gold": 0.1, "cash": 0.2}
    b, _ = committee.combine(base, {i: bear for i in ids}, sh, C["authority"]["start"], 0, C)
    assert a != b and b["equity"] < a["equity"] and sum(b.values()) == pytest.approx(1)
    assert max(abs(b[x] - base[x]) for x in ASSETS) <= C["authority"]["start"]["cap"] + 1e-9


def test_drawdown_guard_blocks_only_added_risk():
    bull = {"equity": 0.9, "bond": 0.05, "gold": 0.0, "cash": 0.05}
    base = {"equity": 0.6, "bond": 0.2, "gold": 0.1, "cash": 0.1}
    w, notes = committee.combine(base, {"a": bull}, {"a": 1}, C["authority"]["start"], -0.2, C)
    assert w == base and notes
    w, _ = committee.combine(base, {"a": {"equity": 0.2, "bond": 0.6, "gold": 0, "cash": 0.2}}, {"a": 1}, C["authority"]["start"], -0.2, C)
    assert w["equity"] < 0.6


def _acc(ret, months=24):
    return {"nav": [["2027-01-04", 100.0], [(date(2027, 1, 4) + timedelta(days=round(30.44 * months))).isoformat(), 100 * (1 + ret)]]}


@pytest.mark.parametrize("com,base,n,want", [(0.2, 0.1, 6, "start"), (0.2, 0.1, 24, "grown"), (0.05, 0.1, 24, "stopped"), (0.104, 0.1, 24, "start")])
def test_record_decides_how_much_the_committee_counts(com, base, n, want):
    got, _ = committee.authority({"accounts": {"committee": _acc(com, n), "base": _acc(base, n)}}, C)
    assert got == C["authority"][want]


def test_member_votes_stay_between_half_and_one_and_a_half():
    L = {"accounts": {"base": _acc(0.1), "a": _acc(5.0), "b": _acc(-0.9), "c": _acc(0.1)}}
    s = committee.member_shares(L, ["a", "b", "c"], C)
    assert sum(s.values()) == pytest.approx(1) and s["a"] / s["b"] == pytest.approx(3)


def test_whole_percent_weights_sum_to_100():
    w = committee.tidy({"equity": 0.5504, "bond": 0.1876, "gold": 0.0803, "cash": 0.1817})
    assert round(sum(w.values()) * 100) == 100 and all(abs(v * 100 - round(v * 100)) < 1e-9 for v in w.values())


# ---------------------------------------------------------------- weekly engine (offline)
def _fetch(fid):
    if fid in ("BAA10Y", "DTB3"):
        d = date(2024, 1, 1)
        return Series(fid, [(d + timedelta(days=k), (2.0 if fid == "BAA10Y" else 4.3) + (k % 50) / 100) for k in range(1200)], "", "")
    return fixture_fetcher(fid)


def _run(d, folder, backend, tmp):
    if not (tmp / "e.sqlite").exists():
        shutil.copy(engine.ROOT / "data/council.sqlite", tmp / "e.sqlite")      # forward-EPS history
    return engine.run(d, "mock" if backend else "data_only", folder=folder, backend=backend, fetcher=_fetch, refresh_history=False,
                      earnings_kw={"get": fixture_earnings_get, "text_of": fixture_earnings_text}, db_path=tmp / "e.sqlite")


def test_engine_decides_monthly_and_keeps_its_records(tmp_path):
    f, b = tmp_path / "fund", MockBackend()
    one = _run("2026-11-21", f, b, tmp_path)
    assert one["decided"] and one["status"] == "ok" and all(m["ai"] for m in one["members"].values()) and one["note"]
    n = len(b.calls)
    assert sum(c["stage"] == "fund_member" for c in b.calls) == 7
    two = _run("2026-11-28", f, b, tmp_path)
    acted = [m for m in two["members"].values() if m["decided_on"] == "2026-11-28"]
    assert all(m["why"] == "조건 충족" for m in acted)          # same month: only members whose own condition was met
    assert sum(c["stage"] == "fund_member" for c in b.calls[n:]) == len(acted)
    assert engine.list_decisions(f) == ["2026-11-21", "2026-11-28"]
    L = json.loads((f / "ledger.json").read_text())
    assert {"committee", "base", "code_only", "marks", "marks:code"} <= set(L["accounts"])


def test_failed_ai_call_falls_back_to_code_and_says_so(tmp_path):
    d = _run("2026-11-28", tmp_path / "fund", MockBackend({("fund_member", "marks"): "schema"}), tmp_path)
    m = d["members"]["marks"]
    assert d["status"] == "ok_with_warnings" and not m["ai"] and m["dial"] == 0 and m["weights"] == m["code_weights"]


def test_first_run_without_indicators_recovers_next_week(tmp_path):
    f = tmp_path / "fund"
    d = engine.run("2026-11-21", "data_only", folder=f, fetcher=_fetch, refresh_history=False, db_path=tmp_path / "none.sqlite",
                   earnings_kw={"get": lambda u: None})
    assert d["status"] == "missing_data" and not d["committee"] and page.load(f) is None
    assert _run("2026-11-28", f, None, tmp_path)["decided"] and page.load(f)


def test_missing_indicator_keeps_the_last_decision(tmp_path):
    f = tmp_path / "fund"
    first = _run("2026-11-21", f, None, tmp_path)

    def broken(fid):
        if fid in ("PCEPILFE", "VIXCLS"):
            raise FredError("down")
        return _fetch(fid)
    d = engine.run("2026-12-05", "data_only", folder=f, fetcher=broken, refresh_history=False, db_path=tmp_path / "e.sqlite",
                   earnings_kw={"get": fixture_earnings_get, "text_of": fixture_earnings_text})
    assert d["status"] == "missing_data" and not d["decided"] and d["committee"]["weights"] == first["committee"]["weights"]


# ---------------------------------------------------------------- pages
def test_pages_build_and_pass_the_site_check(tmp_path):
    from council.site.build import build_site, check_site
    from council.store import RunStore
    f, out = tmp_path / "fund", tmp_path / "site"
    b = MockBackend()
    for d in ("2026-11-07", "2026-11-14", "2026-11-21", "2026-11-28"):
        _run(d, f, b, tmp_path)
    build_site(RunStore(engine.ROOT / "data/runs", engine.ROOT / "data/council.sqlite"), out, f)
    assert check_site(out) == []
    import re
    for n in ("index", "council", "members", "performance", "rules", "history"):
        t = (out / f"{n}.html").read_text()
        nav = t.split('class="ru-bar"')[1].split("</nav>")[0]
        ids = re.findall(r'href="#([^"]+)"', nav)
        assert nav.count('aria-current="page"') == 1 and ids and all(f'id="{i}"' in t for i in ids), n
    idx = (out / "index.html").read_text()
    assert "jihokim1108.github.io/portfolio/" in idx and "data-asset" not in idx      # 계산기는 한 곳에만 둔다
    idx = (out / "index.html").read_text()
    assert "본인의 실제 견해가 아닙니다" in idx and "테스트 데이터" in idx and 'id="sec-scorecard"' in idx
    assert "투자 권유" in (out / "rules.html").read_text() and "S&amp;P 500보다 낮았습니다" in (out / "performance.html").read_text().replace("S&P", "S&amp;P")
    j = json.loads((out / "latest.json").read_text())
    assert j["title"].startswith("테스트 데이터") and len(j["facts"]) == 2 and j["change"]
    old = next((out / "runs").glob("*/index.html")).read_text()
    assert "이전 방식 기록" in old


def test_next_decision_is_the_first_saturday():
    assert page.next_saturday_month("2026-12-28") == "2027-01-02" and page.next_saturday_month("2027-01-02") == "2027-02-06"


def test_headline_is_built_from_the_numbers():
    com = {"weights": {"equity": 0.54, "bond": 0.19, "gold": 0.08, "cash": 0.19}, "base": {"equity": 0.6, "bond": 0.125, "gold": 0.075, "cash": 0.2},
           "code_only": {"equity": 0.55, "bond": 0.19, "gold": 0.08, "cash": 0.18}}
    head, ans = page.headline(com)
    assert head == "기본보다 미국 주식은 6%p 적게, 미 국채는 6.5%p 많이 담았습니다" and "최대 1%p" in ans
    same = {**com, "weights": com["base"], "code_only": com["base"]}
    assert "거의 그대로" in page.headline(same)[0] and "바꾸지 않았습니다" in page.headline(same)[1]
