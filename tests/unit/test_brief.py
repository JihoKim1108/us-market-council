from datetime import date

from council.context.brief import brief_text, filter_events, make_brief
from council.llm.mock import MockBackend
from council.schemas import Brief


def _brief(events):
    return Brief.model_validate({"as_of": "2026-11-28", "events": events})


def ev(d, url="https://example.com/a", title="t"):
    return {"date": d, "title_ko": title, "summary_ko": "s", "category": "연준", "source_url": url, "source_name": "n"}


def test_filter_drops_missing_url_and_out_of_window():
    b = _brief([ev("2026-11-20"), ev("2026-11-21", url=""), ev("2026-10-01"), ev("2026-12-01"), ev("bad-date")])
    kept, dropped = filter_events(b, date(2026, 11, 28), 14)
    assert [k["date"] for k in kept] == ["2026-11-20"]
    assert len(dropped) == 4


def test_schema_requires_fields():
    import pytest
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        Brief.model_validate({"as_of": "x", "events": [{"date": "2026-11-20", "title_ko": "t"}]})


def test_brief_failure_injection_degrades(anchors):
    out, usage = make_brief(MockBackend(fail_plan={("brief", "*"): "schema"}), "2026-11-28", anchors, "sonnet")
    assert out["status"] == "failed" and out["events"] == [] and out["error"]
    assert usage is None
    assert "브리프 없음" in brief_text(out)


def test_brief_text_warns_about_numbers(anchors):
    out, _ = make_brief(MockBackend(), "2026-11-28", anchors, "sonnet")
    assert out["status"] == "ok" and len(out["events"]) >= 5
    assert "숫자는 근거로 쓰지 말 것" in brief_text(out)
