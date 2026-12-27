"""Static inline SVG charts following the research-ui v1 chart rules (B5, RV-13).

At most 2 series + 1 grey baseline per panel, direct end-point labels (no legend), 3–4 grid lines,
title = message sentence, subtitle = unit & period, a source line, <title>/<desc> and a visually
hidden data table for screen readers. Colours come from CSS classes only (theme-aware)."""
from __future__ import annotations

import html
import math
from datetime import date

from council.numfmt import fmt_value

W = 640
PAD_L, PAD_R, PAD_T, PAD_B = 48, 132, 12, 22
PANEL_H = 150


def nice_ticks(lo: float, hi: float, n: int = 4) -> list[float]:
    if hi == lo:
        hi, lo = hi + 1, lo - 1
    raw = (hi - lo) / (n - 1)
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    start = math.floor(lo / step) * step
    ticks = []
    t = start
    while t <= hi + step * 0.5 and len(ticks) < 6:
        ticks.append(round(t, 10))
        t += step
    while len(ticks) > 4:            # keep 3–4 grid lines
        ticks = ticks[::2] if len(ticks) > 5 else ticks[1:]
    return ticks


def _tick_label(v: float, unit: str) -> str:
    if unit == "pt" and abs(v) >= 1000:
        return f"{v:,.0f}"
    if unit == "달러":
        return f"${v:,.0f}"
    s = f"{v:.2f}".rstrip("0").rstrip(".") if abs(v) < 100 else f"{v:,.0f}"
    return s.replace("-", "−")


def _panel(series: list[dict], baseline: dict | None, top: float, x_of, d0: date, d1: date, uid: str) -> list[str]:
    vals = [v for s in series + ([baseline] if baseline else []) for _, v in s["points"]]
    lo, hi = min(vals), max(vals)
    ticks = nice_ticks(lo, hi)
    lo, hi = min(lo, ticks[0]), max(hi, ticks[-1])
    unit = series[0]["unit"]

    def y(v: float) -> float:
        return top + PAD_T + (PANEL_H - PAD_T - PAD_B) * (1 - (v - lo) / (hi - lo if hi != lo else 1))

    out = ['<g class="grid">']
    for t in ticks:
        out.append(f'<line x1="{PAD_L}" x2="{W - PAD_R}" y1="{y(t):.1f}" y2="{y(t):.1f}"/>')
    out.append('</g><g class="axis">')
    for t in ticks:
        out.append(f'<text x="{PAD_L - 6}" y="{y(t) + 4:.1f}" text-anchor="end">{_tick_label(t, unit)}</text>')
    out.append("</g>")
    labels = []
    for s, cls, dot, lab in ([(baseline, "base", "dotb", "labb")] if baseline else []) + \
            [(s, f"s{i + 1}", f"dot{i + 1}", f"lab{i + 1}") for i, s in enumerate(series)]:
        pts = s["points"]
        if not pts:
            continue
        path = " ".join(f"{'M' if k == 0 else 'L'}{x_of(date.fromisoformat(d)):.1f},{y(v):.1f}" for k, (d, v) in enumerate(pts))
        out.append(f'<path class="{cls}" d="{path}"/>')
        lx, ly = x_of(date.fromisoformat(pts[-1][0])), y(pts[-1][1])
        out.append(f'<circle class="{dot}" cx="{lx:.1f}" cy="{ly:.1f}" r="3"/>')
        labels.append([ly, lab, f"{s['short']} {fmt_value(pts[-1][1], s['unit'], s['decimals'])}"])
    labels.sort()
    for i in range(1, len(labels)):                   # keep end labels from overlapping
        if labels[i][0] - labels[i - 1][0] < 20:
            labels[i][0] = labels[i - 1][0] + 20
    for ly, lab, text in labels:
        out.append(f'<text class="lab {lab}" x="{W - PAD_R + 6}" y="{ly + 4:.1f}">{html.escape(text)}</text>')
    return out


def render(chart_id: str, title: str, sub: str, src: str, panels: list[dict]) -> str:
    """panels: [{"series": [...], "baseline": {...}|None}]; series have label/short/unit/decimals/points."""
    allpts = [d for p in panels for s in p["series"] + ([p["baseline"]] if p.get("baseline") else []) for d, _ in s["points"]]
    if not allpts:
        return ""
    d0, d1 = date.fromisoformat(min(allpts)), date.fromisoformat(max(allpts))
    span = max((d1 - d0).days, 1)

    def x_of(d: date) -> float:
        return PAD_L + (W - PAD_L - PAD_R) * ((d - d0).days / span)

    h = PANEL_H * len(panels) + 18
    body: list[str] = []
    for i, p in enumerate(panels):
        body += _panel(p["series"], p.get("baseline"), i * PANEL_H, x_of, d0, d1, f"{chart_id}{i}")
    # x labels: first day of each quarter month inside the range
    body.append('<g class="axis">')
    y_lab = PANEL_H * len(panels) + 6
    m = date(d0.year, d0.month, 1)
    while m <= d1:
        if m >= d0 and m.month in (1, 4, 7, 10):
            body.append(f'<text x="{x_of(m):.1f}" y="{y_lab}" text-anchor="middle">'
                        f'{m.year % 100:02d}.{m.month:02d}</text>')
        m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    body.append("</g>")
    all_series = [s for p in panels for s in ([p["baseline"]] if p.get("baseline") else []) + p["series"]]
    desc = "; ".join(f"{s['label']} 마지막 값 {fmt_value(s['points'][-1][1], s['unit'], s['decimals'])}"
                     f"({s['points'][-1][0]})" for s in all_series if s["points"])
    rows = []
    for s in all_series:
        monthly = {}
        for d, v in s["points"]:
            monthly[d[:7]] = (d, v)
        for d, v in monthly.values():
            rows.append(f"<tr><td>{html.escape(s['label'])}</td><td>{d}</td>"
                        f"<td>{fmt_value(v, s['unit'], s['decimals'])}</td></tr>")
    t_id, d_id = f"{chart_id}-t", f"{chart_id}-d"
    return (f'<figure class="ru-chart" id="{chart_id}">'
            f'<p class="ru-chart-title">{html.escape(title)}</p><p class="ru-chart-sub">{html.escape(sub)}</p>'
            f'<svg viewBox="0 0 {W} {h}" role="img" aria-labelledby="{t_id} {d_id}">'
            f'<title id="{t_id}">{html.escape(title)}</title><desc id="{d_id}">{html.escape(desc)}</desc>'
            + "".join(body) +
            f'</svg><div class="ru-sr"><table><caption>{html.escape(title)} 데이터(월별 마지막 주)</caption>'
            f'<thead><tr><th>지표</th><th>날짜</th><th>값</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
            f'<p class="ru-chart-src">{html.escape(src)}</p></figure>')


def _ser(s: dict, short: str | None = None) -> dict:
    return {**s, "short": short or s["label"]}


def topic(word: str) -> str:
    """word + 은/는 by the final sound."""
    c = word.rstrip()[-1]
    if "가" <= c <= "힣":
        return word + ("은" if (ord(c) - 0xAC00) % 28 else "는")
    return word + ("은" if c.upper() in "LMN013678" else "는")


def _msg_change(s: dict, unit_word: str) -> str:
    """Message-sentence fragment: direction over the charted period (computed, no interpretation)."""
    p = s["points"]
    if len(p) < 2:
        return ""
    diff = p[-1][1] - p[0][1]
    if s["unit"] in ("%", "%p"):
        bp = round(diff * 100)
        word = "올랐다" if bp > 0 else ("내렸다" if bp < 0 else "제자리다")
        return f"{topic(s['label'])} 1년 전보다 {abs(bp)}bp {word}" if bp else f"{topic(s['label'])} 1년 전과 같다"
    pct = (p[-1][1] / p[0][1] - 1) * 100 if p[0][1] else 0
    word = "높다" if pct > 0 else "낮다"
    return f"{topic(s['label'])} {p[0][0][:7].replace('-', '.')}보다 {abs(pct):.1f}% {word}"


def core_charts(cd: dict | None) -> list[str]:
    """The four RV-13 charts; empty list when the run has no chart data (older runs)."""
    if not cd:
        return []
    asof = cd["asof"]
    out = []
    r10, real = cd["rates"]
    if r10["points"]:
        out.append(render("chart-rates", _msg_change({**r10, "label": "미국 10년 국채금리"}, "%"),
                          "파랑 = 10년 국채금리, 주황 점선 = 물가를 뺀 금리 · 단위 %, 주간 값, 최근 1년",
                          f"자료: FRED DGS10·DFII10, 기준일 {asof}",
                          [{"series": [_ser(r10, "10년물"), _ser(real, "실질")]}]))
    hy, vix = cd["risk"]
    if hy["points"] and vix["points"]:
        out.append(render("chart-risk", f"{_msg_change(hy, '%p')}. 아래는 같은 기간 VIX다.",
                          "위: 하이일드 스프레드(%p) · 아래: VIX(pt), 주간 값, 최근 1년",
                          f"자료: FRED BAMLH0A0HYM2·VIXCLS, 기준일 {asof}",
                          [{"series": [_ser(hy, "HY")]}, {"series": [_ser(vix, "VIX")]}]))
    spx, eps = cd["equity"]
    if spx["points"] and len(eps["points"]) >= 4:
        out.append(render("chart-equity", _msg_change({**eps, "label": "앞으로 1년 예상 이익(EPS)"}, "달러"),
                          f"위: S&P 500(pt) · 아래: 선행 12개월 EPS(달러, 저장 이력 {eps['points'][0][0]}~) · 주간 값",
                          f"자료: FRED SP500, FactSet Earnings Insight(EPS = 지수÷선행 P/E 역산), 기준일 {asof}",
                          [{"series": [_ser(spx, "S&P")]}, {"series": [_ser(eps, "EPS")]}]))
    else:
        fed, two, _ = cd["policy"]
        if fed["points"] and two["points"]:
            out.append(render("chart-equity", f"{_msg_change(two, '%')}. 선행 EPS 이력이 4주 미만이라 기준금리·2년물로 대신한다.",
                              "단위 %, 주간 값, 최근 1년 · 회색 = 기준금리 상단",
                              f"자료: FRED DFEDTARU·DGS2, 기준일 {asof}",
                              [{"series": [_ser(two, "2년물")], "baseline": _ser(fed, "상단")}]))
    fed, two, ten = cd["policy"]
    if fed["points"] and two["points"] and ten["points"]:
        out.append(render("chart-policy", f"{_msg_change(two, '%')}. 회색 계단은 기준금리 상단이다.",
                          "단위 %, 주간 값, 최근 1년 · 회색 = 기준금리 상단",
                          f"자료: FRED DFEDTARU·DGS2·DGS10, 기준일 {asof}",
                          [{"series": [_ser(two, "2년물"), _ser(ten, "10년물")], "baseline": _ser(fed, "상단")}]))
    return out
