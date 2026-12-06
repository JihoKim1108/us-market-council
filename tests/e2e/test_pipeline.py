"""Mock E2E: fetch(fixture) -> brief -> R1..R3 -> CIO -> validation -> store -> site,
plus failure injection (REQ-06, REQ-19)."""
import json

import pytest

from council import debate
from council.llm.base import AuthError
from council.llm.mock import MockBackend
from council.site.build import build_site, check_site
from council.store import RUN_FILES, RunStore
from tests.conftest import fixture_earnings_get, fixture_earnings_text, fixture_fetcher
from council.data.fred import FredError

DATE = "2026-11-28"


def run(tmp_path, backend=None, fetcher=fixture_fetcher, date=DATE, store=None, **kw):
    store = store or RunStore(tmp_path / "runs", tmp_path / "db.sqlite")
    kw.setdefault("earnings_get", fixture_earnings_get)
    kw.setdefault("earnings_text", fixture_earnings_text)
    meta = debate.run(date, "mock", backend=backend or MockBackend(), fetcher=fetcher, store=store, **kw)
    return meta, store


def test_full_mock_e2e(tmp_path):
    backend = MockBackend()
    meta, store = run(tmp_path, backend)
    assert meta["status"] == "ok" and meta["exit_code"] == 0
    for name in RUN_FILES:
        assert (store.run_dir(DATE) / name).exists(), name
    r1 = store.load(DATE, "r1.json")["outputs"]
    r2 = store.load(DATE, "r2.json")
    r3 = store.load(DATE, "r3.json")["outputs"]
    cio = store.load(DATE, "cio.json")
    assert len(r1) == len(r3) == 7 and cio["output"]["consensus"]
    assert all(c["verified"] for c in cio["checks"]["consensus"])
    # protocol order and blindness: every R1 call precedes R2/R3/CIO calls
    stages = [c["stage"] for c in backend.calls]
    assert stages[0] == "brief"
    last_r1 = max(i for i, s in enumerate(stages) if s == "r1")
    assert min(i for i, s in enumerate(stages) if s == "r2") > last_r1
    assert stages[-1] == "cio"
    # pairing 1<->7, 2<->6, 3<->5, median rebuts both extremes
    pairing = r2["pairing"]
    ranked = pairing["ranked"]
    assert pairing["targets"][ranked[0]] == [ranked[6]] and pairing["targets"][ranked[2]] == [ranked[4]]
    assert {rb["target_agent"] for rb in r2["outputs"][ranked[3]]["rebuttals"]} == {ranked[0], ranked[6]}
    # every received rebuttal is answered exactly once in R3 (structured acceptance)
    for agent, out in r3.items():
        received = {(src, rb["target_claim_id"]) for src, o in r2["outputs"].items() for rb in o["rebuttals"]
                    if rb["target_agent"] == agent}
        assert {(x["from_agent"], x["claim_id"]) for x in out["responses"]} == received
    # asset-class views: 10 per agent, 10 committee calls, distribution and scorecard saved
    assert all(len(o["asset_views"]) == 10 for o in r3.values())
    assert len(cio["output"]["asset_calls"]) == 10
    assert store.load(DATE, "stats.json")["assets"]["us_equity"]["mid"]["voters"] >= 3
    assert "scored" in store.load(DATE, "scorecard.json")
    assert store.query("SELECT count(*) FROM asset_views")[0][0] == 140
    # CIO used opus alias by default, agents sonnet
    assert {c["model"] for c in backend.calls if c["stage"] == "cio"} == {"opus"}
    assert {c["model"] for c in backend.calls if c["stage"] == "r1"} == {"sonnet"}
    usage = store.load(DATE, "usage.json")
    assert usage["totals"]["calls"] == len(usage["calls"]) >= 1 + 7 + 7 + 7 + 1
    assert store.query("SELECT COUNT(*) FROM scores")[0][0] == 14
    # site from the run
    out = tmp_path / "site"
    build_site(store, out)
    assert check_site(out) == []
    html = (out / "index.html").read_text()
    assert "테스트 데이터" in html and DATE in html
    assert 'id="sec-glance"' in html and 'property="og:description"' in html and 'name="description"' in html
    assert 'id="sec-assets"' in html and "판단 7명" in html and (out / "agents" / "grantham.html").exists()
    assert "그랜섬 에이전트" in html
    meth = (out / "methodology.html").read_text()
    assert 'id="m-glossary"' in meth and 'id="m-usage"' in meth and "r1:" in meth


def test_second_run_checks_previous_falsifiers(tmp_path):
    _, store = run(tmp_path, date="2026-11-21")
    meta, store = run(tmp_path, store=store, date="2026-11-28")
    fc = store.load("2026-11-28", "falsifier_check.json")
    assert fc["previous_run"] == "2026-11-21" and len(fc["items"]) > 0
    assert set(fc["summary"]) == {"triggered", "not_triggered", "no_data"}


def test_fabricated_number_regenerated(tmp_path):
    backend = MockBackend(fail_plan={("r1", "marks"): "fabricate_once"})
    meta, store = run(tmp_path, backend)
    chk = store.load(DATE, "r1.json")["checks"]["marks"]
    assert chk["initial_violations"] >= 1 and chk["regenerations"] == 1 and chk["final_violations"] == []
    assert meta["validation"]["final_violations"] == 0 and meta["status"] == "ok"


def test_fabricated_number_replaced_when_persistent(tmp_path):
    """RV-04: after 2 regenerations the failing sentence is replaced by an anchor-built sentence;
    the replacement is logged in run_meta only and never rendered."""
    backend = MockBackend(fail_plan={("cio", "*"): "fabricate_always"})
    meta, store = run(tmp_path, backend)
    cio = store.load(DATE, "cio.json")
    assert "미검증" not in json.dumps(cio, ensure_ascii=False)
    assert "근거 지표 최신 값" in cio["output"]["one_line_summary_ko"]
    assert meta["validation"]["final_violations"] >= 1 and meta["status"] == "ok_with_warnings"
    assert meta["validation"]["replaced_sentences"] >= 1 and meta["replacements"][0]["stage"] == "cio"
    assert sum(1 for c in backend.calls if c["stage"] == "cio") == 3   # 1 + 2 regenerations
    out = tmp_path / "site"
    build_site(store, out)
    for page in out.rglob("*.html"):
        assert "미검증" not in page.read_text(encoding="utf-8"), page


def test_brief_failure_banner(tmp_path):
    meta, store = run(tmp_path, MockBackend(fail_plan={("brief", "*"): "schema"}))
    assert store.load(DATE, "brief.json")["status"] == "failed"
    assert meta["status"] == "ok_with_warnings" and meta["exit_code"] == 0
    assert len(meta["agents_ok"]) == 7
    out = tmp_path / "site"
    build_site(store, out)
    assert "맥락 브리프 failed" in (out / "index.html").read_text()


def test_one_agent_schema_violation_repeated_gives_partial(tmp_path):
    meta, store = run(tmp_path, MockBackend(fail_plan={("r1", "grantham"): "schema"}))
    assert meta["status"] == "partial" and meta["exit_code"] == 1
    assert "grantham" not in meta["agents_ok"] and len(meta["agents_ok"]) == 6
    assert any("grantham" in w for w in meta["warnings"])
    out = tmp_path / "site"
    build_site(store, out)
    assert check_site(out) == []
    assert "부분 결과" in (out / "index.html").read_text()


def test_fred_series_failure(tmp_path):
    def flaky(fid):
        if fid == "BAMLH0A0HYM2":
            raise FredError("injected")
        return fixture_fetcher(fid)
    meta, store = run(tmp_path, fetcher=flaky)
    anchors = {a["anchor_id"]: a for a in store.load(DATE, "anchors.json")["anchors"]}
    assert anchors["hy_oas"]["freshness"] == "unavailable"
    assert any("BAMLH0A0HYM2" in w for w in meta["warnings"])
    assert meta["status"] in ("ok", "ok_with_warnings")


def test_auth_failure_aborts_immediately(tmp_path):
    backend = MockBackend(fail_plan={("r1", "*"): "auth"})
    meta, store = run(tmp_path, backend, brief_enabled=False)
    assert meta["status"] == "failed" and meta["exit_code"] == 2
    assert not [c for c in backend.calls if c["stage"] in ("r2", "r3", "cio")]
    # each agent attempted at most once (no retry on auth); concurrency may start up to 3
    assert len([c for c in backend.calls if c["stage"] == "r1"]) <= 7
    assert store.load(DATE, "anchors.json")["anchors"]
    out = tmp_path / "site"
    build_site(store, out)
    assert check_site(out) == []


def test_transient_error_retried(tmp_path):
    backend = MockBackend(fail_plan={("r1", "dalio"): "transient_once"})
    meta, _ = run(tmp_path, backend)
    assert meta["status"] == "ok"
    assert len([c for c in backend.calls if c["stage"] == "r1" and c["agent"] == "dalio"]) == 2


def test_cio_fallback_model(tmp_path):
    backend = MockBackend(fail_plan={("cio", "*"): "schema"})
    meta, store = run(tmp_path, backend)
    models = [c["model"] for c in backend.calls if c["stage"] == "cio"]
    assert "opus" in models and "sonnet" in models
    assert any("대체" in w for w in meta["warnings"])
    assert meta["status"] == "partial" and meta["exit_code"] == 1   # fallback also failed (same plan)


def test_data_only_mode(tmp_path):
    store = RunStore(tmp_path / "runs", tmp_path / "db.sqlite")
    meta = debate.run(DATE, "data_only", fetcher=fixture_fetcher, store=store)
    assert meta["status"] == "data_only" and meta["exit_code"] == 0
    out = tmp_path / "site"
    build_site(store, out)
    html = (out / "index.html").read_text()
    assert "에이전트 미실행" in html and "테스트 데이터" not in html
    assert check_site(out) == []


def test_cli_strict_mock_run(tmp_path, monkeypatch):
    from council import cli
    monkeypatch.setattr(debate, "build_anchors", lambda d, f=None, keep=None: __import__("council.data.anchors", fromlist=["x"]).build_anchors(d, fixture_fetcher, keep=keep))
    monkeypatch.setattr(cli, "_store", lambda b: RunStore(tmp_path / "runs", tmp_path / "db.sqlite"))
    monkeypatch.setattr(debate, "paths_for", lambda b: {"runs_dir": tmp_path / "runs", "db_path": tmp_path / "db.sqlite"})
    assert cli.main(["debate", "--backend", "mock", "--date", DATE, "--strict"]) == 0


def test_reuse_brief_keeps_original_brief(tmp_path):
    """Past-date re-run: the brief saved on that date is reused, no new brief call."""
    store = RunStore(tmp_path / "runs", tmp_path / "db.sqlite")
    original = {"status": "ok", "as_of": DATE, "error": None,
                "events": [{"date": DATE, "title_ko": "원본 사건", "summary_ko": "원본 요약.", "category": "연준",
                            "source_url": "https://example.org/a", "source_name": "Example"}]}
    store.save(DATE, "brief.json", original)
    backend = MockBackend(fail_plan={("brief", "*"): "schema"})  # would fail if called
    meta, store = run(tmp_path, backend, store=store, reuse_brief=True)
    assert meta["status"] == "ok"
    assert store.load(DATE, "brief.json")["events"][0]["title_ko"] == "원본 사건"
    assert not any(c.get("stage") == "brief" for c in store.load(DATE, "usage.json")["calls"])
