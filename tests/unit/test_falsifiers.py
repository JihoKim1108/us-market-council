from council import falsifiers as fz


def _prev():
    r3 = {"outputs": {"marks": {"falsifiers": [
        {"anchor_id": "ust10y", "op": ">", "threshold": 4.5, "horizon_weeks": 4, "meaning_ko": "a"},
        {"anchor_id": "vix", "op": "<", "threshold": 20.0, "horizon_weeks": 4, "meaning_ko": "b"},
        {"anchor_id": "cpi_yoy", "op": ">=", "threshold": 3.0, "horizon_weeks": 8, "meaning_ko": "c"},
        {"anchor_id": "hy_oas", "op": "<=", "threshold": 3.77, "horizon_weeks": 4, "meaning_ko": "d"}]}}}
    cio = {"output": {"watchlist": [{"title_ko": "t", "anchor_id": "nope_anchor", "op": ">", "threshold": 1, "why_ko": "w"}]}}
    return r3, cio


def test_check_statuses(anchors):
    r3, cio = _prev()
    res = fz.check("2026-11-21", r3, cio, anchors)
    st = {(i["owner"], i["anchor_id"]): i["status"] for i in res["items"]}
    assert st[("marks", "ust10y")] == "triggered"          # 4.85 > 4.5
    assert st[("marks", "vix")] == "not_triggered"         # 26.80 < 20 false
    assert st[("marks", "cpi_yoy")] == "no_data"           # base month missing
    assert st[("marks", "hy_oas")] == "triggered"          # 3.77 <= 3.77
    assert st[("cio", "nope_anchor")] == "no_data"
    assert res["summary"] == {"triggered": 2, "not_triggered": 1, "no_data": 2}


def test_distance_and_first_run(anchors):
    r3, cio = _prev()
    item = fz.check("2026-11-21", r3, cio, anchors)["items"][0]
    assert item["distance"] == round(4.5 - 4.85, 6)
    first = fz.check(None, None, None, anchors)
    assert first["note_ko"] == "이전 회차 없음" and first["items"] == []
    assert fz.check_text(first) == "이전 회차 없음"
