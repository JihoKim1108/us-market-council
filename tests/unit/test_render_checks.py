"""Rendered-output checks on real pages (RV-05 number format, RV-14 style frequency)."""
from council.site.build import number_render_problems, style_render_problems, tidy_text


def test_tidy_text_minus_only_in_visible_text():
    page = ('<p data-x="-1">1주 -29bp, 점수는 -1로, 2026-12-05, 10Y-3Y</p>'
            '<script>var a = -2;</script><style>.a{margin:-3px}</style>')
    out = tidy_text(page)
    assert "1주 −29bp, 점수는 −1로, 2026-12-05, 10Y-3Y" in out
    assert 'data-x="-1"' in out and "var a = -2;" in out and "margin:-3px" in out


def test_number_check_flags_raw_and_ignores_formatted():
    assert number_render_problems("<p>임계 240000.0 이상, 변화 -2.0</p>")
    assert number_render_problems("<p>240,000건, −2.0%, 2026-12-05, 커밋 cea663589b8e</p>") == []
    assert number_render_problems('<div class="ru-sr"><table><td>240000</td></table></div>') == []


def test_style_check_per_main_section_and_per_paragraph():
    good = ('<section id="sec-glance"><p>단정이다. 다만 확실하지 않다.</p></section>'
            '<section id="sec-appendix"></section><section id="sec-compare"><p>불확실하다.</p><p>불확실하다.</p></section>')
    assert style_render_problems(good) == []
    bad_section = '<section id="sec-glance"><p>불확실하다.</p><p>알 수 없다.</p></section>'
    assert any("#sec-glance" in p for p in style_render_problems(bad_section))
    bad_para = '<section id="sec-compare"><p>가설이다. 또 가설이다.</p></section>'
    assert any("paragraph" in p for p in style_render_problems(bad_para))


def test_shell_skeleton_matches_partials_and_flags_drift():
    from council.site import shell_dom, ui
    from council.site.build import shell_skeleton
    page = (ui.partial("site-header.html", CUR_HOME="", CUR_PF="", CUR_INV=' aria-current="page"', CUR_APT="")
            + "<main id=\"main\"></main>"
            + ui.partial("site-footer.html", SOURCES="<ul><li>FRED</li></ul>", DISCLAIMER="<p>면책</p>",
                         GENERATED="<p>생성</p>"))
    assert shell_dom.skeleton(page) == shell_skeleton()
    assert shell_dom.skeleton(page.replace('class="ru-site-nav"', 'class="nav"')) != shell_skeleton()
    assert shell_dom.skeleton(page.replace('<h2 id="ft-gen">', '<h3 id="ft-gen">')) != shell_skeleton()


def test_bare_dot_zero_flagged_except_anchor_display_and_numeric_cells():
    assert number_render_problems("<p>평균 ≤ 3.0 → 낙관</p>")
    assert number_render_problems("<p>미시간 심리 48.0</p>", allowed={"48.0"}) == []
    assert number_render_problems('<table><tr><td class="num">9.0</td></tr></table>') == []
    assert number_render_problems("<p>±3.0% 와 4.0%p</p>") == []
