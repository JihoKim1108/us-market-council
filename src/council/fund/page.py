"""View models and pages of the paper fund. Every number here is computed by code."""
from __future__ import annotations

import html
import json
from datetime import date, timedelta
from pathlib import Path

from council.config import agent_ids
from council.fund import backtest, book, history, members
from council.fund.engine import FUND_DIR, list_decisions, procedures
from council.fund.history import ASSETS
from council.numfmt import fmt_threshold
from council.personas import all_cards
from council.store import read_json

FUND_PAGES = ("members", "performance", "rules")
FUND_IDS = ["site-header", "report-head", "sec-mix", "sec-calc", "sec-why", "sec-how", "sec-members", "sec-change", "sec-perf",
            "site-footer", "disclaimer"]
OP_KO = {">": "넘으면", "<": "밑돌면", ">=": "이상이면", "<=": "이하면"}
ACCOUNT_KO = {"committee": "최종 포트폴리오", "code_only": "AI 판단을 뺀 포트폴리오", "base": "기본 포트폴리오", "sixty_forty": "주식 60·채권 40", "sp500": "S&P 500"}


FRAME_KO = {"sonders": "경제 지표와 시장의 폭", "yardeni": "기업 이익과 성장", "elerian": "금리와 중앙은행", "mauboussin": "주가에 담긴 기대",
            "marks": "신용과 투자 심리", "dalio": "빚과 통화", "grantham": "비싸면 결국 내려온다"}
PLAIN_KO = (("하이일드 스프레드(OAS)", "신용 낮은 회사채의 가산금리"), ("선행 EPS 4주 변화율(이익 수정 방향 대용치)", "이익 전망의 4주 변화"), ("S&P 500 선행 12개월 P/E", "S&P 500 PER(앞으로 1년 이익 기준)"),
            ("S&P 500 분기 EPS 증가율(Q4 2026 추정)", "S&P 500 분기 이익 증가율(추정)"), ("10년 실질금리(TIPS)", "물가를 뺀 10년 금리"), ("달러 지수(광의)", "달러 지수"))
JUMP = {"rules": [("r-flow", "매주 하는 일"), ("r-base", "기본 포트폴리오"), ("r-limits", "AI 위원회의 권한"), ("r-ai", "AI가 정하는 것"), ("r-limit", "실제 돈에 쓰기 전에")]}


def plain(label: str) -> str:
    for a, b in PLAIN_KO:
        label = label.replace(a, b)
    return label


def jump(kind: str, v: dict) -> list[tuple[str, str]]:
    """이동 바의 목차."""
    if kind == "members":
        return [(m["id"], m["short"]) for m in v["members"]]
    if kind == "performance":
        live, rest = [("sec-live", "모의 운용 기록")], [("sec-backtest", "과거 검증"), ("sec-caveats", "그대로 믿으면 안 되는 이유")]
        return live + rest if v["live"]["since"] else rest + live
    if kind == "council":
        week = ([("sec-split", "가장 크게 갈린 점")] if v["w"]["note"] else []) + [("sec-views", "위원 7명의 해석")] if v.get("w") else []
        return week + [("sec-mix", "모의 비중"), ("sec-why", "왜 이렇게 담았나"), ("sec-how", "비중을 정한 과정"), ("sec-members", "위원 7명의 모의 비중"), ("sec-change", "다시 결정할 조건"), ("sec-perf", "성과")]
    if kind == "history":
        return ([("h-reports", "주간 보고서")] if v.get("reports") else []) + [("h-list", "모의 포트폴리오"), ("h-old", "이전 방식(토론형)")]
    return JUMP[kind]


def headline(com: dict) -> tuple[str, str]:
    """제목과 답은 AI가 아니라 숫자로 만든다. 기본 비중보다 2%p 이상 달라진 자산만 말한다."""
    c = members.cfg()["assets"]
    d = {a: round(com["weights"][a] * 100) - com["base"][a] * 100 for a in ASSETS}
    say = lambda a: f"{josa(c[a]['label_ko'], '은', '는')} {num(round(abs(d[a]), 1))}%p {'많이' if d[a] > 0 else '적게'}"  # noqa: E731
    big = sorted((a for a in ASSETS if abs(d[a]) >= 2), key=lambda a: d[a])
    head = f"기본보다 {', '.join(say(a) for a in ([big[0], big[-1]] if len(big) > 1 else big))} 담았습니다" if big else "기본 비중을 거의 그대로 따릅니다"
    ai = max(abs(com["weights"][a] - com["code_only"][a]) for a in ASSETS) * 100
    tail = f"AI의 판단이 바꾼 폭은 자산마다 최대 {num(round(ai, 1))}%p이고, 나머지는 코드가 계산했습니다." if ai >= 0.5 else "AI의 판단은 비중을 바꾸지 않았습니다. 모두 코드가 계산한 값입니다."
    return head, ", ".join(f"{c[a]['label_ko']} {round(com['weights'][a] * 100)}%" for a in ASSETS) + "입니다. " + tail


def pct(x: float, d: int = 1, sign: bool = False) -> str:
    s = f"{x * 100:+.{d}f}" if sign else f"{x * 100:.{d}f}"
    s = s if float(s) else f"{0:.{d}f}"
    return s.replace("-", "−") + "%"


def seg(w: dict[str, float]) -> list[dict]:
    c = members.cfg()["assets"]
    return [{"id": a, "label": c[a]["label_ko"], "pct": round(w.get(a, 0) * 100)} for a in ASSETS]


def num(v) -> str:
    if isinstance(v, str):
        return v
    s = f"{v:,.1f}" if v != int(v) else f"{int(v):,}"
    return s.replace("-", "−")


def short(i: str) -> str:
    return all_cards()[i]["label_ko"].replace(" 에이전트", "")


def fallback_note(com: dict) -> dict:
    """Plain sentences for an issue without AI text (data-only run or a failed call)."""
    c = members.cfg()["assets"]
    d = {a: com["weights"][a] - com["base"][a] for a in ASSETS}
    more = max(ASSETS, key=lambda a: d[a])
    less = min(ASSETS, key=lambda a: d[a])
    weak = [c[a]["label_ko"] for a, up in com["trend"].items() if not up]
    head = (f"기본보다 {josa(c[less]['label_ko'], '을', '를')} 덜 담고 {josa(c[more]['label_ko'], '을', '를')} 더 담았습니다." if d[more] >= 0.005
            else "기본 포트폴리오를 그대로 따릅니다.")
    return {"headline_ko": head, "reasons": [], "summary_ko":
            (f"{josa(', '.join(weak), '은', '는')} 최근 10개월 평균보다 낮아 기본 비중도 절반으로 줄어 있습니다." if weak else
             "주식, 국채, 금 모두 최근 10개월 평균보다 높습니다.")}


def josa(word: str, a: str, b: str) -> str:
    ch = word[-1]
    return word + (a if "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 else b)


def next_saturday_month(d: str) -> str:
    """First Saturday of the next month: the next scheduled decision."""
    x = date.fromisoformat(d)
    x = date(x.year + (x.month == 12), x.month % 12 + 1, 1)
    return (x + timedelta(days=(5 - x.weekday()) % 7)).isoformat()


def exits_vm(doc: dict, amap: dict) -> list[dict]:
    out = []
    for i, m in doc["members"].items():
        for e in m["exits"]:
            a = amap.get(e["anchor_id"])
            if not a or a["value"] is None:
                continue
            gap = abs(a["value"] - e["threshold"]) / max(abs(e["threshold"]), 1e-6)
            out.append({"who": short(i), "id": i, "cond": f"{plain(a['label_ko'])} {fmt_threshold(e['threshold'], a)} {OP_KO[e['op']]}",
                        "now": a["display"], "why": e["meaning_ko"], "gap": gap})
    return sorted(out, key=lambda x: x["gap"])


def member_vm(i: str, doc: dict, ledger: dict, amap: dict) -> dict:
    m, card, proc, mc = doc["members"][i], all_cards()[i], procedures()[i], members.cfg()["members"][i]
    p, b = book.perf(ledger["accounts"][i]), book.perf(ledger["accounts"]["base"])
    k = book.perf(ledger["accounts"][f"{i}:code"])
    d = m["dial"]
    dial = ("AI 판단 없음(코드 계산만)" if not m["ai"] else "더한 판단 없음" if d == 0 else
            f"{mc['dial_ko']} {'+' if d > 0 else '−'}{abs(d):g}: {mc['plus_ko'] if d > 0 else mc['minus_ko']}")
    return {"id": i, "short": short(i), "name_en": card["name_en"], "frame": FRAME_KO.get(i, card["framework_ko"]), "ai_short": "코드 계산만" if not m["ai"] else "AI 조정 없음" if d == 0 else "AI가 조정", "seg": seg(m["weights"]), "code_seg": seg(m["code_weights"]),
            "equity": round(m["weights"]["equity"] * 100), "steps": [{**s, "value": num(s["value"])} for s in m["steps"]], "dial": dial, "dial_v": d, "ai": m["ai"],
            "moved": seg(m["weights"]) != seg(m["code_weights"]), "reason": m["reason_ko"], "against": m["against_ko"], "lesson": m["lesson_ko"], "decided_on": m["decided_on"], "why": m["why"],
            "evidence": [f"{plain(amap[a]['label_ko'])} {amap[a]['display']}" for a in m["evidence_anchor_ids"] if a in amap],
            "exits": [e for e in exits_vm({"members": {i: m}}, amap)], "proc": proc, "docs": card["sources"],
            "share": pct(doc["committee"]["shares"][i], 0), "ret": pct(p["ret"], 1, True) if p else None,
            "vs": pct(p["ret"] - b["ret"], 1, True).replace("%", "%p") if p and b else None,
            "added": pct(p["ret"] - k["ret"], 1, True).replace("%", "%p") if p and k else None}


# ------------------------------------------------------------------ charts
def line_chart(cid: str, title: str, sub: str, src: str, series: list[dict], ticks: list[float], fmt, tick=None, log: bool = False, years: int = 10) -> str:
    """One axis, direct end labels, hover handled by fund.js, and a table for screen readers."""
    import math
    tick = tick or fmt
    w, h, l, r, t, b = 720, 300, 58, 150, 12, 26
    pts = [d for s in series for d, _ in s["points"]]
    d0, d1 = min(pts), max(pts)
    n0, span = _mon(d0), max(_mon(d1) - _mon(d0), 1e-9)
    f = math.log if log else (lambda v: v)
    lo, hi = f(ticks[0]), f(ticks[-1])
    X = lambda d: l + (w - l - r) * (_mon(d) - n0) / span  # noqa: E731
    Y = lambda v: t + (h - t - b) * (1 - (f(v) - lo) / (hi - lo))  # noqa: E731
    g = "".join(f'<line x1="{l}" x2="{w - r}" y1="{Y(k):.1f}" y2="{Y(k):.1f}"/>' for k in ticks)
    ax = "".join(f'<text x="{l - 6}" y="{Y(k) + 4:.1f}" text-anchor="end">{tick(k)}</text>' for k in ticks)
    y0, y1 = int(d0[:4]), int(d1[:4])
    for y in range(y0 - y0 % years + (years if y0 % years else 0), y1 + 1, years):
        ax += f'<text x="{X(f"{y}-01"):.1f}" y="{h - 6}" text-anchor="middle">{y}</text>'
    lines, labs = "", []
    for s in series:
        path = " ".join(f"{'M' if k == 0 else 'L'}{X(d):.1f},{Y(v):.1f}" for k, (d, v) in enumerate(s["points"]))
        lines += f'<path class="fl {s["cls"]}" d="{path}"/>'
        labs.append([Y(s["points"][-1][1]), s])
    labs.sort(key=lambda x: x[0])
    for k in range(1, len(labs)):
        labs[k][0] = max(labs[k][0], labs[k - 1][0] + 20)
    lab = "".join(f'<circle class="fd {s["cls"]}" cx="{w - r + 9}" cy="{y:.1f}" r="4"/><text class="flab" x="{w - r + 18}" y="{y + 4:.1f}">{html.escape(s["short"])}</text>' for y, s in labs)
    data = {"x": [l, w - r], "names": [s["short"] for s in series], "cls": [s["cls"] for s in series], "d": [d for d, _ in series[0]["points"]],
            "v": [[fmt(v) for _, v in s["points"]] for s in series], "t": [round(_mon(d) - n0, 3) for d, _ in series[0]["points"]]}
    rows = {}
    for s in series:
        for d, v in s["points"]:
            rows.setdefault(d[:4], {})[s["short"]] = fmt(v)
    table = "".join(f"<tr><td>{y}</td>" + "".join('<td class="num">' + x.get(s['short'], '') + '</td>' for s in series) + "</tr>" for y, x in rows.items())
    return (f'<figure class="ru-chart fund-chart" id="{cid}"><p class="ru-chart-title">{html.escape(title)}</p><p class="ru-chart-sub">{html.escape(sub)}</p>'
            f'<div class="fund-plot"><svg viewBox="0 0 {w} {h}" role="img" aria-label="{html.escape(title)}"><g class="grid">{g}</g><g class="axis">{ax}</g>{lines}'
            f'<line class="fx" y1="{t}" y2="{h - b}" hidden/>{lab}</svg><div class="fund-tip" hidden></div></div>'
            f'<script type="application/json">{json.dumps(data, ensure_ascii=False)}</script>'
            f'<details class="us-more"><summary>연말 값을 표로 보기</summary><div class="ru-table-wrap"><table class="ru-table ru-compact"><thead><tr><th>연도</th>'
            + "".join(f"<th>{html.escape(s['short'])}</th>" for s in series) + f'</tr></thead><tbody>{table}</tbody></table></div></details>'
            f'<p class="ru-chart-src">{html.escape(src)}</p></figure>')


def _mon(d: str) -> float:
    p = [int(x) for x in d.split("-")]
    return p[0] * 12 + p[1] + ((p[2] - 1) / 31 if len(p) > 2 else 0)


def backtest_vm() -> dict:
    res = backtest.run_all(history.load())
    names = {"base": "기본 포트폴리오", "sixty_forty": "주식 60·채권 40", "sp500": "S&P 500", "static": "추세 규칙 없음"}
    growth, dd = [], []
    for k, cls in (("sp500", "c-ref"), ("sixty_forty", "c-alt"), ("base", "c-main")):
        v, peak, g, u = 1.0, 1.0, [], []
        for ym, r in res["series"][k]:
            v *= 1 + r
            peak = max(peak, v)
            g.append((ym, v))
            u.append((ym, v / peak - 1))
        growth.append({"short": names[k], "cls": cls, "points": g})
        dd.append({"short": names[k], "cls": cls, "points": u})
    src = "자료: Shiller S&P 500 월자료, FRED GS10·TB3MS, 금 월평균 가격"
    table = [{"name": names[k], "main": k == "base", "cells": [{"p": p, "cagr": pct(s["cagr"]), "mdd": pct(s["mdd"]), "sharpe": f"{s['sharpe']:.2f}"} for p, s in res["table"][k].items()]}
             for k in ("base", "sixty_forty", "sp500", "static")]
    b, s6, sp = (res["table"][k]["전체"] for k in ("base", "sixty_forty", "sp500"))
    return {"res": res, "table": table, "periods": list(backtest.PERIODS), "last": res["last_month"], "ok": sum(n["ok"] for n in res["neighbours"]), "n": len(res["neighbours"]),
            "headline": {"base": (pct(b["cagr"]), pct(b["mdd"])), "sixty": (pct(s6["cagr"]), pct(s6["mdd"])), "sp": (pct(sp["cagr"]), pct(sp["mdd"]))},
            "charts": [line_chart("chart-growth", "1975년에 넣은 1이 얼마가 됐나", "배당 포함, 세전, 로그 눈금", src, growth, [1, 3, 10, 30, 100, 300, 1000], lambda v: f"{v:,.0f}배" if v >= 10 else f"{v:.1f}배", tick=lambda v: f"{v:,.0f}배", log=True),
                       line_chart("chart-dd", "가장 높았던 때보다 얼마나 내려갔나", "월평균 가격 기준", src, dd, [-0.5, -0.4, -0.3, -0.2, -0.1, 0], lambda v: pct(v, 0))]}


def live_vm(ledger: dict) -> dict:
    rows = []
    for k in ("committee", "code_only", "base", "sixty_forty", "sp500"):
        p = book.perf(ledger["accounts"][k])
        rows.append({"name": ACCOUNT_KO[k], "main": k == "committee", "ret": pct(p["ret"], 1, True) if p else "—", "mdd": pct(p["mdd"]) if p else "—"})
    p = book.perf(ledger["accounts"]["committee"])
    chart = ""
    if p and len(ledger["accounts"]["committee"]["nav"]) >= 4:
        ser = [{"short": ACCOUNT_KO[k], "cls": c, "points": [(d, v) for d, v in ledger["accounts"][k]["nav"]]}
               for k, c in (("sp500", "c-ref"), ("base", "c-alt"), ("committee", "c-main"))]
        vals = [v for s in ser for _, v in s["points"]]
        from council.site.charts import nice_ticks
        tk = nice_ticks(min(vals), max(vals))
        chart = line_chart("chart-live", "모의 운용을 시작한 뒤", "시작 = 100", "자료: FRED, 금 월평균 가격", ser, tk, lambda v: f"{v:.1f}", tick=lambda v: f"{v:g}", years=1)
    pend = ledger["accounts"]["committee"]["pending"]
    return {"rows": rows, "since": p["since"] if p else None, "until": p["until"] if p else None, "chart": chart, "pending": pend}


def load(folder: Path = FUND_DIR) -> dict | None:
    dates = list_decisions(folder)
    if not dates:
        return None
    docs = [read_json(folder / "decisions" / f"{d}.json") for d in dates]
    if not docs[-1]["committee"]:          # no decision could be made yet (indicators missing on the very first run)
        return None
    return {"doc": docs[-1], "docs": docs, "ledger": read_json(folder / "ledger.json"),
            "amap": {a["anchor_id"]: a for a in read_json(folder / "anchors" / f"{dates[-1]}.json")["anchors"]}}


def view(f: dict) -> dict:
    doc, ledger, amap, c = f["doc"], f["ledger"], f["amap"], members.cfg()
    com = doc["committee"]
    if com["authority_ko"].startswith("기록이"):      # wording stored with the 2026-12-28 issue; the record itself is not edited
        com = {**com, "authority_ko": f"첫 {c['authority']['review_months']}개월은 {com['authority']['share']:.0%}로 고정합니다."}
    note = doc.get("note") or fallback_note(com)
    head, ans = headline(com)
    prev = com.get("previous")
    ms = sorted((member_vm(i, doc, ledger, amap) for i in agent_ids()), key=lambda m: -m["equity"])
    rows = [{"id": a, "label": c["assets"][a]["label_ko"], "meaning": c["assets"][a]["meaning_ko"], "etf": ", ".join(c["assets"][a]["etf"]), "now": round(com["weights"][a] * 100),
             "base": num(round(com["base"][a] * 100, 1)), "prev": round(prev[a] * 100) if prev else None, "down": a in com["trend"] and not com["trend"][a],
             "code": round(com["code_only"][a] * 100)} for a in ASSETS]
    hist = [{"date": d["run_date"], "decided": d["decided"], "seg": seg(d["committee"]["weights"]), "head": (d.get("note") or fallback_note(d["committee"]))["headline_ko"],
             "why": ", ".join(sorted({m["why"] for m in d["members"].values() if m["decided_on"] == d["run_date"]}))} for d in reversed(f["docs"]) if d["committee"]]
    moved = sum(m["ai"] and m["dial_v"] != 0 for m in ms)
    ai_text = f"7명 중 {moved}명은 AI가 코드 계산을 조정했고, {7 - moved}명은 계산대로 두었습니다." if moved else "이번에는 7명 모두 코드가 계산한 비중 그대로입니다."
    return {"doc": doc, "com": com, "note": note, "headline": head, "answer": ans, "ai_text": ai_text, "rows": rows, "members": ms, "exits": exits_vm(doc, amap)[:4], "exits_n": sum(len(m["exits"]) for m in ms), "seg": seg(com["weights"]),
            "share_pct": pct(com["authority"]["share"], 0), "cap": pct(com["authority"]["cap"], 0).replace("%", "%p"), "next": next_saturday_month(com["decided_on"]), "live": live_vm(ledger), "history": hist, "is_mock": doc["backend"] == "mock",
            "ai_any": any(m["ai"] for m in ms), "ai_n": sum(m["ai"] for m in ms), "cfg": c, "review": doc.get("review"), "weak": [r["label"] for r in rows if r["down"]]}


def latest_json(v: dict, url: str, published: str | None) -> dict:
    prev = v["com"].get("previous")
    diff = [f"{r['label']} {r['prev']}% → {r['now']}%" for r in v["rows"] if prev and r["prev"] != r["now"]]
    w = {r["id"]: r["now"] for r in v["rows"]}
    return {"title": "테스트 데이터(mock) — 공개용 아님" if v["is_mock"] else f"미국 증시 모의 운용: {v['headline']}", "headline": v["headline"],
            "date": v["doc"]["run_date"], "label": "미국 · AI 투자위원 7명의 모의 운용", "summary": v["answer"], "url": url, "status": v["doc"]["status"], "published": published,
            "facts": [{"label": "주식 비중", "value": f"{w['equity']}%"}, {"label": "현금 비중", "value": f"{w['cash']}%"}],
            "change": ("비중 그대로" if prev and not diff else ", ".join(diff[:2]) if prev else "첫 결정")}
