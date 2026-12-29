"""D-031: real interval wording, missing Saturdays and the overdue check."""
import json
from datetime import datetime

import pytest

from council import cli, issues
from council.site.build import build_site
from council.store import RunStore

DATES = ["2026-11-28", "2026-12-05", "2026-12-12", "2026-12-24"]


@pytest.mark.parametrize("prev,cur,label", [
    ("2026-12-12", "2026-12-24", "직전 회차(12/12, 12일 전)"),
    ("2026-12-05", "2026-12-12", "지난주"), ("2026-12-06", "2026-12-12", "지난주"), ("2026-12-04", "2026-12-12", "지난주"),
    ("2026-12-07", "2026-12-12", "직전 회차(12/7, 5일 전)"), ("2026-12-03", "2026-12-12", "직전 회차(12/3, 9일 전)")])
def test_last_week_only_for_6_to_8_days(prev, cur, label):
    assert issues.gap(prev, cur)["label"] == label


def test_no_previous_issue():
    assert issues.gap(None, "2026-11-28") is None


def test_missing_saturday_uses_recorded_cause():
    m = issues.missing(DATES)
    assert [x["label"] for x in m] == ["12/19 발행 없음"]
    assert "403" in m[0]["reason"] and "/actions/runs/" in m[0]["url"]


def test_unknown_cause_is_not_invented():
    m = issues.missing(["2027-01-02", "2027-01-16"])
    assert [(x["date"], x["reason"], x["url"]) for x in m] == [("2027-01-09", "사유 확인 안 됨", None)]


def _kst(*a):
    return datetime(*a, tzinfo=issues.KST)


def test_overdue_boundaries():
    d = DATES[:3]
    assert issues.overdue(d, _kst(2026, 12, 19, 14, 16)) is None            # 유예 시간 안
    assert issues.overdue(d, _kst(2026, 12, 19, 14, 30))["slot"] == "2026-12-19"
    assert issues.overdue(d, _kst(2026, 12, 23, 9))["last"] == "2026-12-12"
    assert issues.overdue(DATES, _kst(2026, 12, 24, 12)) is None            # 늦게라도 발행됨
    assert issues.overdue(DATES, _kst(2026, 12, 26, 15))["slot"] == "2026-12-26"
    assert issues.overdue(DATES + ["2026-12-25"], _kst(2026, 12, 26, 15)) is None  # 예정대로 돌면 UTC로는 금요일


def test_overdue_command_exit_code(monkeypatch, capsys):
    monkeypatch.setattr("council.fund.engine.list_decisions", lambda *a: [])      # the repo's own fund issues must not matter
    monkeypatch.setattr("council.weekly.report.list_reports", lambda *a: [])
    class S:
        def list_runs(self):
            return ["2020-01-04"]
    monkeypatch.setattr(cli, "_store", lambda b: S())
    assert cli.main(["overdue"]) == 3
    assert capsys.readouterr().out.startswith("발행 지연: ")


def test_published_pages_show_real_interval(tmp_path):
    from council.config import paths_for
    p = paths_for("claude_cli")
    build_site(RunStore(p["runs_dir"], p["db_path"]), tmp_path)
    page = (tmp_path / "runs/2026-12-24/index.html").read_text(encoding="utf-8")
    assert "직전 회차(12/12, 12일 전) 대비" in page and "지난주 대비" not in page
    assert "지난주 대비" in (tmp_path / "runs/2026-12-12/index.html").read_text(encoding="utf-8")
    arch = (tmp_path / "archive.html").read_text(encoding="utf-8")
    assert "12/19 발행 없음" in arch and "HTTP 403" in arch
    assert json.loads((tmp_path / "latest.json").read_text(encoding="utf-8"))["published"] >= "2026-12-24"
