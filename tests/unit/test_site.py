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
