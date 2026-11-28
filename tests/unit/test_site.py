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


def test_tab2_sections_in_required_ids():
    assert "sec-debate-map" in REQUIRED_IDS and "sec-compare" in REQUIRED_IDS


def _rounds():
    r1 = {"a": {"score": 2, "core_thesis_ko": "하나. 둘. 셋.", "evidence": [], "falsifiers": [],
                "claims": [{"claim_id": "c1", "text_ko": "A의 주장1"}, {"claim_id": "c2", "text_ko": "A의 주장2"}]},
          "b": {"score": -2, "core_thesis_ko": "x.", "evidence": [], "falsifiers": [],
                "claims": [{"claim_id": "c1", "text_ko": "B의 주장1"}]},
          "m": {"score": 0, "core_thesis_ko": "y.", "evidence": [], "falsifiers": [],
                "claims": [{"claim_id": "c1", "text_ko": "M의 주장1"}]}}
    r2 = {"b": {"rebuttals": [{"target_agent": "a", "target_claim_id": "c2", "argument_ko": "첫 문장. 둘째. 셋째.",
                               "evidence_anchor_ids": ["ust10y"]}], "concessions_ko": []},
          "a": {"rebuttals": [{"target_agent": "b", "target_claim_id": "c1", "argument_ko": "반박.",
                               "evidence_anchor_ids": ["ust10y"]}], "concessions_ko": ["인정"]},
          "m": {"rebuttals": [{"target_agent": "a", "target_claim_id": "c2", "argument_ko": "중앙 반박.",
                               "evidence_anchor_ids": ["ust10y"]},
                              {"target_agent": "b", "target_claim_id": "c1", "argument_ko": "중앙 반박2.",
                               "evidence_anchor_ids": ["ust10y"]}], "concessions_ko": []}}
    r3 = {"a": {"final_score": 1, "reason_ko": "낮춤. 이유.", "agrees_with": [], "disagrees_with": [],
                "responses": [{"from_agent": "b", "claim_id": "c2", "verdict": "수용", "note_ko": "받아들임"},
                              {"from_agent": "m", "claim_id": "c2", "verdict": "불수용", "note_ko": "거절"}]},
          "b": {"final_score": -2, "reason_ko": "유지.", "agrees_with": [], "disagrees_with": []},
          "m": {"final_score": 0, "reason_ko": "유지.", "agrees_with": [], "disagrees_with": []}}
    return r1, r2, r3


def test_debate_thread_attaches_rebuttals_to_claims():
    from council.site.build import debate_thread
    r1, r2, r3 = _rounds()
    t = debate_thread("a", r1, r2, r3, {"ust10y": {"label_ko": "미 국채 10년"}})
    assert [len(c["rebuttals"]) for c in t["claims"]] == [0, 2]
    first = t["claims"][1]["rebuttals"][0]
    assert first["from"] == "b" and first["lead"] == "첫 문장. 둘째." and first["rest"] == "셋째."
    assert first["evidence"] == ["미 국채 10년"]
    assert first["response"]["verdict"] == "수용" and first["response"]["tone"] == "pos"
    assert t["claims"][1]["rebuttals"][1]["response"]["verdict"] == "불수용"
    assert t["sent"] == [{"to": "b", "target_no": 1, "target_text": "B의 주장1", "lead": "반박.", "rest": ""}]
    assert t["received_n"] == 2 and t["has_responses"] and t["concessions"] == ["인정"]
    old = debate_thread("b", r1, r2, r3, {})          # run recorded before responses existed
    assert not old["has_responses"] and old["claims"][0]["rebuttals"][0]["response"] is None


def test_debate_map_pairs_and_median():
    from council.site.build import debate_map
    r1, r2, r3 = _rounds()
    m = debate_map({"ranked": ["a", "m", "b"], "median_agent": "m"}, r1, r2, r3)
    assert [x["agent"] for x in m[0]["members"]] == ["a", "b"] and m[0]["members"][0]["moved"]
    assert {(e["src"], e["tgt"], tuple(e["claims"])) for e in m[0]["edges"]} == {("a", "b", (1,)), ("b", "a", (2,))}
    assert m[1]["median"] and {e["tgt"] for e in m[1]["edges"]} == {"a", "b"}


def test_zero_score_has_no_sign():
    from council.site.build import score_str
    assert score_str(0) == "0" and score_str(2) == "+2" and score_str(-1) == "-1"
