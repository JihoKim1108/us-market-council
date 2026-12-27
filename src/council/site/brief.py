"""First screen and folding (D-033): what changed, the closest conditions, scorecard line, debate digest.
Everything is built by code from stored outputs; nothing here rewrites an agent's text."""
from __future__ import annotations

import html
import re

from council.config import CONFIG_DIR, assets, load_yaml
from council.numfmt import fmt_threshold
from council.scoring import round_pairs, round_summary

OP_KO = {">": "초과", "<": "미만", ">=": "이상", "<=": "이하"}


def near_table() -> dict[str, float]:
    return load_yaml(CONFIG_DIR / "moves.yaml").get("near") or {}


def near_display(anchors_doc: dict) -> dict[str, dict]:
    amap = {a["anchor_id"]: a for a in anchors_doc.get("anchors") or []}
    return {k: {"label": (amap.get(k) or {}).get("label_ko", k), "text": fmt_threshold(v, amap.get(k))} for k, v in near_table().items()}


def closeness(anchor_id: str, threshold: float, value: float | None, near: dict[str, float]) -> float | None:
    """Distance to the threshold in units of config/moves.yaml `near` (1 or less = near). None = cannot tell."""
    if value is None or not near.get(anchor_id):
        return None
    return abs(float(threshold) - float(value)) / near[anchor_id]


def _gap_text(anchor_id: str, threshold: float, amap: dict) -> str:
    a = amap.get(anchor_id) or {}
    if a.get("value") is None:
        return "-"
    d = int(a.get("decimals") or 0)
    t = fmt_threshold(round(abs(float(threshold) - round(float(a["value"]), d)), d), a).lstrip("+")
    return t[:-1] + "%p" if t.endswith("%") else t


def falsifier_vm(fc: dict, amap: dict, names: dict) -> dict:
    """Met and near conditions first (same condition from several members merged), the rest folded per member."""
    near, items = near_table(), fc.get("items") or []
    groups: dict[tuple, dict] = {}
    owners: dict[str, list[dict]] = {}
    for i in items:
        a = amap.get(i["anchor_id"]) or {}
        c = closeness(i["anchor_id"], i["threshold"], i.get("current_value"), near)
        row = {"cond": f"{a.get('label_ko', i['anchor_id'])} {fmt_threshold(i['threshold'], a or None)} {OP_KO.get(i['op'], i['op'])}",
               "current": i.get("current_display") or "-", "meaning": i["meaning_ko"], "status": i["status"],
               "who": names.get(i["owner"], "CIO"), "close": c}
        owners.setdefault(row["who"], []).append(row)
        if i["status"] == "triggered" or (i["status"] == "not_triggered" and c is not None and c <= 1):
            g = groups.setdefault((i["anchor_id"], i["op"], float(i["threshold"])),
                                  {**row, "whos": [], "gap": _gap_text(i["anchor_id"], i["threshold"], amap)})
            if row["who"] not in g["whos"]:
                g["whos"].append(row["who"])
    first = sorted(groups.values(), key=lambda g: (g["status"] != "triggered", g["close"] if g["close"] is not None else 9))
    return {"n": len(items), "met": sum(i["status"] == "triggered" for i in items),
            "no_data": sum(i["status"] == "no_data" for i in items),
            "near_n": sum(g["status"] != "triggered" for g in first), "first": first,
            "owners": [{"who": w, "rows": r, "met": sum(x["status"] == "triggered" for x in r)} for w, r in owners.items()]}


def next_conditions(scenarios: list[dict], amap: dict, n: int = 3) -> list[dict]:
    """The n committee conditions closest to being met; views that share one condition are merged."""
    near, merged = near_table(), {}
    for s in scenarios:
        c = closeness(s["anchor_id"], s["raw_threshold"], (amap.get(s["anchor_id"]) or {}).get("value"), near)
        m = merged.setdefault((s["anchor_id"], s["op"], s["raw_threshold"]),
                              {"cond": f"{s['label']} {s['threshold']} {s['op']}", "current": s["current"], "close": c,
                               "gap": _gap_text(s["anchor_id"], s["raw_threshold"], amap), "effects": []})
        m["effects"].append(f"{s['asset']} {s['short']} {s['view']} → {s['new_view']}")
    return sorted(merged.values(), key=lambda m: m["close"] if m["close"] is not None else 1e9)[:n]


# Everyday names for the indicators that decide a view (first screen only; detail pages keep the full labels).
PLAIN_LABEL = {"ust10y": "미국 10년 국채금리", "ust2y": "미국 2년 국채금리", "ust30y": "미국 30년 국채금리",
               "real10y": "물가를 뺀 10년 금리", "hy_oas": "위험한 회사채의 가산금리", "vix": "주가 변동성 지수(VIX)",
               "usd_broad": "달러 지수", "sp500_chg_4w_pct": "S&P 500의 4주 등락률", "core_pce_yoy": "근원 물가(PCE) 상승률",
               "fwd_eps_chg_4w_pct": "기업 이익 전망의 4주 변화", "erp_proxy": "국채 대신 주식을 들 때 더 기대하는 수익"}
def _josa(word: str, pair: tuple[str, str]) -> str:
    """word + the particle that fits its last sound (pair = after a final consonant, after a vowel)."""
    c = word.rstrip(")")[-1]
    closed = (ord(c) - 0xAC00) % 28 > 0 if "가" <= c <= "힣" else c in "013678LMN"
    return word + pair[0 if closed else 1]


PLAIN_OP = {">": "넘으면", ">=": "이상이면", "<": "아래로 가면", "<=": "이하이면"}


def plain_conditions(scenarios: list[dict], amap: dict, n: int = 3) -> list[dict]:
    """next_conditions in everyday words: '달러 지수가 128.00을 넘으면' / '달러(단기)를 확대로 바꾼다'."""
    raw_op = {v: k for k, v in OP_KO.items()}
    names = {(s["label"], s["threshold"], s["op"]): s for s in scenarios}
    out = []
    for c in next_conditions(scenarios, amap, n):
        s = next(x for k, x in names.items() if f"{k[0]} {k[1]} {k[2]}" == c["cond"])
        op = raw_op.get(s["op"], s["op"])
        eff = [f"{x['asset']}({x['short']}) 판단을 {x['new_view']}{'으' if x['new_view'] == '중립' else ''}로 바꾼다" for x in scenarios
               if (x["anchor_id"], x["op"], x["raw_threshold"]) == (s["anchor_id"], s["op"], s["raw_threshold"])]
        out.append({**c, "cond": " ".join([_josa(PLAIN_LABEL.get(s["anchor_id"], s["label"]), ("이", "가")),
                                       _josa(s["threshold"], ("을", "를")) if op == ">" else s["threshold"], PLAIN_OP[op]]),
                    "effects": eff})
    return out


def lean_line(rows: list[dict]) -> str:
    """One sentence that points at the views with a direction, so they do not drown among the neutral ones."""
    lab = {"short": "단기", "mid": "중기"}
    lean = [f"{r['label']}({lab[h['h']]} {h['call']})" for r in rows for h in r["horizons"] if h["call"] in ("확대", "축소")]
    if not any(h["call"] for r in rows for h in r["horizons"]):
        return ""
    return ("방향이 뚜렷한 판단: " + ", ".join(lean)) if lean else "이번에는 방향이 뚜렷한 자산이 없습니다."


def plain_vm(cio: dict | None, written: dict | None, r1: dict, names: dict) -> dict:
    """First-screen text: the CIO's plain block, else a stored rewrite (plain.json), else the CIO's own wording."""
    if not cio:
        return {"headline": None, "summary": None, "reasons": [], "debate": None}
    p = cio.get("plain") or written or {}
    c = (cio.get("conflicts") or [None])[0]
    debate = None
    if c:
        def side(key: str, ids: list[str]) -> dict:
            text = p.get(key) or " ".join(re.split(r"(?<=[.!?])\s+", (r1.get(ids[0]) or {}).get("core_thesis_ko", ""))[:2])
            return {"who": [names.get(i, i).replace(" 에이전트", "") for i in ids], "text": text}
        debate = {"question": p.get("question_ko") or c["axis_title_ko"],
                  "sides": [side("side_a_ko", c["side_a_agents"]), side("side_b_ko", c["side_b_agents"])]}
    reasons = p.get("reasons") or cio.get("consensus") or []
    return {"headline": p.get("headline_ko") or cio["regime_label_ko"], "summary": p.get("summary_ko") or cio["one_line_summary_ko"],
            "reasons": [{"title": x["title_ko"], "detail": x["detail_ko"]} for x in reasons], "debate": debate}


def score_vm(sc: dict | None, first_due: dict | None) -> dict:
    """No scored view yet: one line. Afterwards: the committee next to 'always neutral'."""
    sc = sc or {}
    if sc.get("scored"):
        rows = []
        for h, lab in (("short", "단기(4주 뒤)"), ("mid", "중기(12주 뒤)")):
            c = (sc["by_owner"].get("cio") or {}).get(h) or {}
            b = ((sc.get("baselines") or {}).get("always_neutral") or {}).get(h) or {}
            rows.append({"label": lab, **{k: (f"{r['rate'] * 100:.0f}% ({r['hits']}/{r['n']})" if r.get("rate") is not None else "채점 전")
                                          for k, r in (("cio", c), ("neutral", b))}})
        return {"rows": rows, "line": None}
    due = min((d for d in (first_due or {}).values() if d), default=None)
    if not due:
        return {"rows": [], "line": "채점할 자산군 판단이 아직 없습니다."}
    _, m, d = due.split("-")
    n = sc.get("pending_count")
    return {"rows": [], "line": f"첫 채점 예정일 {int(m)}/{int(d)}" + (f", 대기 {n:,}건" if n else "")}


MIN_CHANGED = 26   # below this many scored changes the comparison is labelled "참고용"


def _md(iso: str) -> str:
    _, m, d = iso.split("-")
    return f"{int(m)}/{int(d)}"


def _hit_rate(hits: int, n: int) -> str:
    return f"{hits / n * 100:.0f}% ({hits}/{n})" if n else "채점 전"


def rounds_vm(runs: list[dict], sc: dict | None, as_of: str, names: dict) -> dict | None:
    """Hit rate before (R1) and after (R3) the debate, and what became of the views the debate changed (D-034)."""
    data = round_pairs(runs, sc, as_of)
    pairs = data["pairs"]
    if not pairs:
        return None
    cfg = assets()
    alab = {a["id"]: a["label_ko"] for a in cfg["assets"]}
    t = round_summary(pairs)
    lead = (f"{data['runs']}개 회차에서 토론 전후로 모두 낸 판단 {t['n']:,}건 가운데 "
            + (f"토론 뒤 바뀐 것은 {t['changed']:,}건입니다." if t["changed"] else "토론 뒤 바뀐 것은 없습니다."))
    waiting = [p["due_date"] for p in pairs if p["changed"] and p["realised"] is None]
    if t["changed_scored"]:
        verdict = (f"바뀐 판단 중 채점된 {t['changed_scored']}건: 토론 뒤 맞게 됨 {t['improved']}건, "
                   f"틀리게 됨 {t['worsened']}건, 전후 모두 틀림 {t['both_missed']}건.")
    else:
        verdict = ("바뀐 판단은 아직 채점되지 않았습니다" + (f"(가장 이른 예정일 {_md(min(waiting))})" if waiting else "")
                   + (". 그때까지 전후 적중률은 같습니다." if t["scored"] else ".")) if t["changed"] else ""
    rows, agents = [], []
    if t["scored"]:
        for h, lab in (("short", "단기(4주 뒤)"), ("mid", "중기(12주 뒤)")):
            s = round_summary([p for p in pairs if p["horizon"] == h])
            rows.append({"label": lab, "r1": _hit_rate(s["r1_hits"], s["scored"]), "r3": _hit_rate(s["r3_hits"], s["scored"]),
                         "changed": f"{s['changed_scored']}건"})
    for a in dict.fromkeys(p["agent"] for p in pairs):
        s = round_summary([p for p in pairs if p["agent"] == a])
        agents.append({"id": a, "name": names.get(a, a), "n": s["n"], "changed": s["changed"],
                       "r1": _hit_rate(s["r1_hits"], s["scored"]), "r3": _hit_rate(s["r3_hits"], s["scored"])})
    def result(p: dict) -> str:
        if p["realised"] is None:
            return f"채점 전({_md(p['due_date'])} 예정)" if p["due_date"] > as_of else "채점 대기(지표 미발표)"
        return f"실제 {p['realised']}: " + ("맞게 됨" if p["r3_hit"] else "틀리게 됨" if p["r1_hit"] else "전후 모두 틀림")
    changes = [{"date": p["run_date"], "name": names.get(p["agent"], p["agent"]),
                "slot": f"{alab.get(p['asset'], p['asset'])} {'단기' if p['horizon'] == 'short' else '중기'}",
                "r1": p["r1"], "r3": p["r3"], "result": result(p)}
               for p in sorted(pairs, key=lambda p: p["run_date"], reverse=True) if p["changed"]]
    return {"lead": lead, "verdict": verdict, "rows": rows, "agents": agents, "changes": changes,
            "note": bool(t["scored"]) and t["changed_scored"] < MIN_CHANGED, "min_changed": MIN_CHANGED}


def headings(vm: dict) -> dict[str, str]:
    """Section titles say what the section shows; numbers come from the same view model."""
    amap = {a["anchor_id"]: a for a in vm["anchors"]}
    f, wow = vm["fcv"], vm["assets_vm"]["wow"]
    pe, avg = amap.get("fwd_pe") or {}, amap.get("fwd_pe_10y_avg") or {}
    moved = [a for a in vm["agents"] if a["delta"]]
    n_ev = len(vm["calv"]["events"])
    return {
        "wow": "" if not wow else f"{wow['gap']['label']} 대비 달라진 것",
        "review": f"지난 조건 {f['n']}개 가운데 {f['met']}개 충족" if f["n"] else "지난 조건 점검",
        "calendar": f"다음 7일 공식 일정 {n_ev}건" if n_ev else "다음 7일에는 공식 일정이 없음",
        "assets": "자산별 자세한 근거",
        "charts": "금리·위험·주가·정책 흐름",
        "earnings": (f"선행 P/E {pe['display']}, 10년 평균 {avg['display']}" if pe.get("value") is not None and avg.get("value") is not None
                     else "S&P 500 이익·밸류에이션"),
        "anchors": "판단에 쓴 거시 지표",
        "debate": (f"위원 {len(vm['agents'])}명 토론, 점수를 바꾼 위원 {len(moved)}명" if vm["agents"] else "위원 토론"),
        "appendix": "뉴스 맥락과 데이터 한계"}


def latest_extras(vm: dict) -> dict:
    """Home card: two numbers and one change (the hub falls back to the summary without them)."""
    amap = {a["anchor_id"]: a for a in vm["anchors"]}
    facts = []
    for aid, lab, arrow in (("sp500_chg_1w_pct", "S&P 500 1주", True), ("ust10y", "미 국채 10년", False)):
        a = amap.get(aid) or {}
        if a.get("value") is not None:
            mark = ("▲ " if a["value"] > 0 else "▼ " if a["value"] < 0 else "") if arrow else ""
            facts.append({"label": lab, "value": mark + a["display"]})
    out: dict = {"facts": facts}
    wow = vm["assets_vm"]["wow"]
    if wow:
        c = wow["changes"]
        out["change"] = (f"{c[0]['asset']} {c[0]['short']} {c[0]['before']} → {c[0]['after']}" + (f" 외 {len(c) - 1}건" if len(c) > 1 else "")
                         if c else "자산군 시각 그대로")
    if vm["cio"]:
        out["headline"] = vm["plain"]["headline"]
    return out


# Short explanations added once, after the first use in body text.
GLOSS = [("실질금리", "물가를 뺀 금리"), ("하이일드", "신용등급이 낮은 회사채"), ("위험 프리미엄", "국채 대신 주식을 들 때 더 받는 수익"),
         ("반증 조건", "판단이 틀렸다고 볼 조건"), ("근원 PCE", "식품·에너지를 뺀 물가"), ("선행 EPS", "앞으로 1년 예상 주당순이익"),
         ("VIX", "주가 변동성 지수"), ("기대인플레이션", "시장이 예상하는 물가 상승률")]
_VOID = {"br", "img", "input", "hr", "meta", "link", "path", "line", "circle", "rect", "polyline", "polygon"}
_SKIP = {"script", "style", "svg", "button", "a", "h1", "h2", "h3", "h4", "summary", "head", "header", "footer", "nav", "th", "figure"}


def gloss(page: str) -> str:
    left, out, stack = dict(GLOSS), [], []
    for part in re.split(r"(<[^>]+>)", page):
        if part.startswith("<"):
            m = re.match(r"<(/?)([a-zA-Z0-9]+)", part)
            if m:
                tag = m.group(2).lower()
                if m.group(1):
                    while stack and stack.pop()[0] != tag:
                        pass
                elif tag not in _VOID and not part.endswith("/>"):
                    stack.append((tag, tag in _SKIP or 'class="term"' in part or "ru-sr" in part))
        elif left and part.strip() and any(t in ("p", "li", "td") for t, _ in stack) and not any(s for _, s in stack):
            for w in [w for w in left if w in part]:
                part = part.replace(w, f'{w}<span class="ru-gloss">({html.escape(left.pop(w))})</span>', 1)
        out.append(part)
    return "".join(out)
