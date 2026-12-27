from council.site.build import DATA_IDS, DEBATE_IDS, RECORD_IDS, REQUIRED_IDS, badge_for, check_page, initials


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
              "sec-brief", "sec-limits", "sec-compare", "sec-matrix", "disclaimer", "summary-md",
              "sec-charts", "sec-calendar", "sec-earnings", "sec-review", "sec-appendix"):
        assert i in REQUIRED_IDS + DEBATE_IDS + RECORD_IDS + DATA_IDS           # D-033: 토론 섹션은 debate.html에 있다


def test_rv12_order_check_detects_misplaced_section(tmp_path):
    from council.site.build import ORDER_IDS
    body = "".join(f'<section id="{i}"><h2>섹션 내용입니다 {i}</h2></section>' for i in ORDER_IDS)
    ok = tmp_path / "ok.html"
    ok.write_text(f'<html lang="ko"><head><meta name="viewport" content="w"></head><body>{body}</body></html>')
    assert check_page(ok, ORDER_IDS) == []
    swapped = ORDER_IDS[:]
    swapped[1], swapped[2] = swapped[2], swapped[1]
    bad = tmp_path / "bad.html"
    bad.write_text('<html lang="ko"><head><meta name="viewport" content="w"></head><body>'
                   + "".join(f'<section id="{i}"><h2>섹션 내용입니다 {i}</h2></section>' for i in swapped) + "</body></html>")
    assert any("RV-12" in p for p in check_page(bad, ORDER_IDS))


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
    assert "sec-debate-map" in DEBATE_IDS and "sec-compare" in DEBATE_IDS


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
    assert score_str(0) == "0" and score_str(2) == "+2" and score_str(-1) == "−1"


def test_card_lines_use_derived_anchors(amap):
    from council.site.build import card_lines
    m = {k: v.model_dump() for k, v in amap.items()}
    ust = card_lines("ust10y", m)
    assert [(x["label"], x["arrow"], x["display"]) for x in ust] == [("1주", "▼", "−22bp"), ("4주", "▼", "−20bp")]
    assert card_lines("gdp_real_saar", m)[0] == {"label": "직전 분기", "display": "2.2%", "arrow": ""}
    assert [x["label"] for x in card_lines("hy_oas", m)] == ["1주", "4주"]
    assert card_lines("core_pce_yoy", m) == []


def test_core_cards_are_eight_and_terms_exist():
    from council.site.build import ANCHOR_TERMS, CORE_ANCHORS, GLOSSARY
    assert len(CORE_ANCHORS) == 8
    assert set(ANCHOR_TERMS.values()) <= set(GLOSSARY)


def test_glance_stacks_ties_and_reads_cio():
    from council.site.build import glance
    agents = [{"name_ko": n, "bar_score": s, "group": {"css": "g-cond"}} for n, s in
              (("가", 1), ("나", -1), ("다", -1), ("라", -1), ("마", -3))]
    stats = {"r3": {"mean": -1.0, "median": -1.0, "stdev": 1.26}, "stance_label_ko": "방어 우위"}
    cio = {"regime_label_ko": "국면", "one_line_summary_ko": "요약",
           "consensus": [{"title_ko": "합의", "supporting_agents": ["a", "b", "c", "d"]}],
           "conflicts": [{"axis_title_ko": "충돌", "side_a_agents": ["a"], "side_b_agents": ["b"]}]}
    g = glance(cio, stats, agents, {"a": "에이", "b": "비"})
    assert g["max_stack"] == 3 and sorted(d["y"] for d in g["dots"] if d["score"] == -1) == [8, 21, 34]
    assert g["consensus"] == {"title": "합의", "n": 4} and g["conflict"]["a"] == ["에이"]
    assert glance(None, {}, agents, {}) is None


def test_og_image_and_meta(tmp_path):
    from council.site.build import share_meta
    from council.site.og import find_font
    vm = {"run_date": "2026-11-28", "glance": {"regime": "국면", "summary": "요약입니다.", "mean": -1.0,
                                               "stance": "방어 우위", "dots": [{"score": -1}, {"score": 2}]}}
    m = share_meta(vm, tmp_path / "og.png", "")
    assert m["page_description"] == "요약입니다. (투자 권유 아님)" and m["og_title"] == "국면 · 2026-11-28"
    assert m["page_url"].startswith("https://")
    if find_font():
        assert (tmp_path / "og.png").stat().st_size > 10_000 and m["og_image"].endswith("/og.png")
    else:
        assert m["og_image"] is None
    m2 = share_meta({"run_date": "2026-11-28", "glance": None}, tmp_path / "x" / "og.png", "runs/x/index.html")
    assert "데이터 전용" in m2["page_description"] and m2["page_url"].endswith("runs/x/index.html")
