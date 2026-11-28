from council.site.build import REQUIRED_IDS, badge_for, check_page, initials


def test_badges_rule_based():
    assert badge_for("ust10y", 4.85)["label"] == "고금리 부담"
    assert badge_for("gdp_real_saar", 4.3)["label"] == "강세/확장"
    assert badge_for("claims_4wk", 196000)["label"] == "하방 경직"
    assert badge_for("vix", 26.8)["label"] == "경계"
    assert badge_for("vix", None) is None and badge_for("unknown", 1) is None


def test_initials_avatar():
    assert initials("Mohamed El-Erian") == "ME" and initials("Ed Yardeni") == "EY"


def test_check_page_detects_missing_and_empty(tmp_path):
    p = tmp_path / "x.html"
    p.write_text('<html lang="ko"><head><meta name="viewport" content="w"></head><body>'
                 '<section id="sec-anchors"><h2>1</h2></section></body></html>')
    probs = check_page(p, ["sec-anchors", "sec-cio"])
    assert "x.html: missing #sec-cio" in probs and "x.html: #sec-anchors is empty" in probs


def test_required_ids_cover_spec():
    for i in ("sec-anchors", "sec-spectrum", "sec-agent-detail", "sec-crosscheck", "sec-cio", "sec-falsifier-check",
              "sec-brief", "sec-limits", "sec-compare", "sec-matrix", "disclaimer", "usage-summary", "copy-summary"):
        assert i in REQUIRED_IDS


def test_decision_path_joins_anchor_values():
    from council.site.build import decision_path, track_x
    amap = {"ust10y": {"label_ko": "미 국채 10년", "display": "4.85%"}}
    o1 = {"score": -2, "evidence": [{"anchor_id": "ust10y", "interpretation_ko": "높다"}],
          "falsifiers": [{"anchor_id": "ust10y", "op": ">", "threshold": 5.1, "horizon_weeks": 4, "meaning_ko": "m"}]}
    o3 = {"final_score": -1, "falsifiers": [{"anchor_id": "ust10y", "op": ">=", "threshold": 5.2, "horizon_weeks": 8,
                                            "meaning_ko": "m"}]}
    o2 = {"rebuttals": [{"target_agent": "marks"}, {"target_agent": "marks"}]}
    p = decision_path(o1, o3, o2, amap)
    assert p["evidence"][0]["display"] == "4.85%" and p["evidence"][0]["why"] == "높다"
    assert p["falsifiers"][0]["threshold"] == 5.2 and p["falsifiers"][0]["current"] == "4.85%"   # R3 final wins
    assert p["targets"] == ["marks"]
    assert (p["r1_x"], p["r3_x"]) == (track_x(-2), track_x(-1)) == (228, 284)
    assert decision_path(o1, None, None, {})["r3_x"] is None


def test_decision_path_section_in_required_ids():
    assert "sec-decision-path" in REQUIRED_IDS
