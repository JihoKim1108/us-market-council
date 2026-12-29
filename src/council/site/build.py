"""Build the static dashboard from the run archive (REQ-11)."""
from __future__ import annotations

import html
import json
import re
import shutil
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from council.config import agent_ids, assets, indicators, settings
from council.personas import all_cards
from council import issues
from council.site import brief as brief_mod
from council.site import sections, shell_dom, ui
from council.site.og import render_og
from council.numfmt import fmt_distance, fmt_plain, fmt_score, fmt_threshold
from council.schemas import Anchor
from council.store import RUN_FILES, RunStore
from council.validate import _anchor_ids_in, scrub_legacy_marks

HERE = Path(__file__).parent
KST = timezone(timedelta(hours=9))

DISCLAIMER = ("투자 권유 아님 · 에이전트 출력은 공개 저작 기반 프레임워크를 적용한 AI 생성물이며 "
              "해당 인물의 실제 견해가 아님 · 데이터: FRED·FactSet Earnings Insight")
PERSONA_NOTE = "공개 저작 기반 프레임워크 적용 · 본인 견해 아님"
SOURCES_HTML = ("<p>거시 지표: FRED(미 세인트루이스 연준, 시리즈별 원 출처 표기). S&amp;P 500 이익·밸류에이션: "
                "FactSet Earnings Insight 공개 보고서의 수치만 발행일과 함께 인용(문장·차트 미전재). "
                "일정: 연준·BLS·BEA 공식 일정표. 가공·해석은 본 사이트의 책임이다.</p>")

FUND_SOURCES = "<p>FRED, FactSet Earnings Insight, Shiller S&amp;P 500, 월평균 금 가격</p>"
FUND_DISCLAIMER = "투자 권유가 아닙니다. 위원은 공개된 글을 바탕으로 만든 AI이며, 본인의 실제 견해가 아닙니다."

GROUPS = {
    "growth": {"label": "성장·수급 우호", "css": "g-growth"},
    "conditional": {"label": "선별·조건부 경계", "css": "g-cond"},
    "valuation": {"label": "밸류에이션·금리·구조 경계", "css": "g-val"},
}

CORE_ANCHORS = ["gdp_real_saar", "core_pce_yoy", "unrate", "payrolls_chg", "fed_upper", "ust10y", "hy_oas", "sp500"]

# secondary lines on core cards: (derived anchor id, label, is_change)
CARD_CHANGES: dict[str, list[tuple[str, str, bool]]] = {
    "gdp_real_saar": [("gdp_real_saar_prev", "직전 분기", False)],
    "unrate": [("unrate_chg", "전월 대비", True)],
    "ust10y": [("ust10y_chg_1w_bp", "1주", True), ("ust10y_chg_4w_bp", "4주", True)],
    "hy_oas": [("hy_oas_chg_1w_bp", "1주", True), ("hy_oas_chg_4w_bp", "4주", True)],
    "sp500": [("sp500_chg_1w_pct", "1주", True), ("sp500_chg_4w_pct", "4주", True),
              ("sp500_from_52w_high_pct", "52주 고점 대비", True)],
}

# plain-language glossary (shown as tooltips and on the methodology page)
GLOSSARY: dict[str, str] = {
    "앵커": "에이전트가 쓸 수 있는 유일한 숫자 출처. FRED에서 코드가 매 회차 수집·계산한 값이다.",
    "bp": "베이시스 포인트. 0.01%p. 금리가 4.85%에서 4.63%로 내리면 −22bp.",
    "%p": "퍼센트포인트. 두 비율의 단순 차이(예: 4.2%→4.1%는 −0.1%p).",
    "OAS": "하이일드 스프레드. 투기등급 회사채 금리가 같은 만기 국채보다 얼마나 높은지. 커질수록 신용 불안이 크다는 뜻.",
    "VIX": "S&P 500 옵션 가격으로 계산한 향후 30일 예상 변동성. 높을수록 시장 불안이 크다.",
    "근원 PCE": "식품·에너지를 뺀 개인소비지출 물가. 연준이 물가 목표(2%)를 판단할 때 중시한다.",
    "실질금리": "물가연동국채(TIPS) 10년 금리. 물가 상승분을 뺀 금리로, 높을수록 주식 할인율 부담이 크다.",
    "기대인플레이션": "10년 국채와 물가연동국채 금리의 차이로 본 시장의 향후 10년 평균 물가 예상.",
    "R1·R2·R3": "토론 라운드. R1 블라인드 판단(서로 안 봄) → R2 짝지은 상대 주장 반박 → R3 반박을 검토해 최종 점수 결정.",
    "반증 조건": "이 조건이 충족되면 자기 판단이 틀렸다고 보겠다는 기계 판독형 조건(지표 + 비교 + 임계값). 다음 회차에 코드가 자동 점검한다.",
    "CIO": "토론 전체를 종합해 국면과 합의·충돌을 정리하는 최고투자책임자 역할의 AI.",
    "신선도": "관측 기간이 끝난 뒤 얼마나 지났는지. 일간 5영업일, 주간 14일, 월간 45일, 분기 120일 이내면 최신.",
    "확대·중립·축소": "자산군에 대한 일반적 방향 시각. 확대 = 비중을 늘릴 만한 환경, 축소 = 줄일 만한 환경. 개인별 비중이나 매매 지시가 아니다.",
    "기권": "그 에이전트의 프레임워크로는 해당 자산군·기간을 판단할 근거가 없다는 뜻. 근거 없는 판단을 지어내지 않기 위한 선택이다.",
}
ANCHOR_TERMS = {"hy_oas": "OAS", "vix": "VIX", "core_pce_yoy": "근원 PCE", "real10y": "실질금리",
                "breakeven10y": "기대인플레이션"}


def card_lines(anchor_id: str, amap: dict) -> list[dict]:
    out = []
    for did, label, is_change in CARD_CHANGES.get(anchor_id, []):
        a = amap.get(did)
        if not a or a.get("value") is None:
            continue
        v = a["value"]
        arrow = ("▲" if v > 0 else "▼" if v < 0 else "→") if is_change else ""
        out.append({"label": label, "display": a["display"], "arrow": arrow})
    return out


def glance(cio: dict | None, stats: dict, agents: list[dict], names: dict) -> dict | None:
    """Top-of-page summary built only from stored CIO output and code-computed stats."""
    r3 = (stats or {}).get("r3") or {}
    if not agents or r3.get("mean") is None:
        return None
    g = {"mean": r3["mean"], "median": r3["median"], "stdev": r3["stdev"], "stance": stats.get("stance_label_ko"),
         "mean_x": track_x(r3["mean"]),
         "dots": [],
         "regime": None, "summary": None, "consensus": None, "conflict": None}
    seen: dict[int, int] = {}
    for a in agents:                      # tied scores stack upward so every member stays visible
        k = seen.get(a["bar_score"], 0)
        seen[a["bar_score"]] = k + 1
        g["dots"].append({"name": a["name_ko"], "score": a["bar_score"], "x": track_x(a["bar_score"]),
                          "y": 34 - k * 13, "css": a["group"]["css"], "group": a["group"].get("label", "")})
    g["max_stack"] = max(seen.values())
    if cio:
        g["regime"], g["summary"] = cio["regime_label_ko"], cio["one_line_summary_ko"]
        if cio.get("consensus"):
            c = cio["consensus"][0]
            g["consensus"] = {"title": c["title_ko"], "n": len(c["supporting_agents"])}
        if cio.get("conflicts"):
            c = cio["conflicts"][0]
            g["conflict"] = {"title": c["axis_title_ko"],
                             "a": [names.get(x, x) for x in c["side_a_agents"]],
                             "b": [names.get(x, x) for x in c["side_b_agents"]]}
    return g


# (anchor_id, [(upper_bound_exclusive_or_None, badge, tone)]) — fixed rules, documented in methodology
BADGE_RULES: dict[str, list[tuple[float | None, str, str]]] = {
    "gdp_real_saar": [(0, "위축", "neg"), (1, "정체", "warn"), (2.5, "완만한 성장", "neu"), (None, "강세/확장", "pos")],
    "core_pce_yoy": [(2.2, "목표 근접", "pos"), (3.0, "목표 상회", "warn"), (None, "고물가", "neg")],
    "cpi_mom": [(0.25, "안정", "pos"), (0.35, "다소 높음", "warn"), (None, "가속", "neg")],
    "core_cpi_mom": [(0.25, "안정", "pos"), (0.35, "다소 높음", "warn"), (None, "가속", "neg")],
    "unrate": [(4.0, "완전고용권", "pos"), (4.6, "완만한 둔화", "neu"), (None, "고용 악화", "neg")],
    "payrolls_chg": [(0, "고용 감소", "neg"), (100, "둔화", "warn"), (None, "견조", "pos")],
    "claims_4wk": [(225000, "하방 경직", "pos"), (275000, "경계", "warn"), (None, "악화", "neg")],
    "claims": [(225000, "하방 경직", "pos"), (275000, "경계", "warn"), (None, "악화", "neg")],
    "fed_upper": [(2.5, "완화적", "pos"), (4.0, "중립권", "neu"), (None, "긴축적", "warn")],
    "ust10y": [(3.5, "완화적", "pos"), (4.5, "중립권", "neu"), (None, "고금리 부담", "warn")],
    "ust2y": [(3.0, "완화적", "pos"), (4.5, "중립권", "neu"), (None, "고금리 부담", "warn")],
    "ust30y": [(4.0, "완화적", "pos"), (5.0, "중립권", "neu"), (None, "고금리 부담", "warn")],
    "real10y": [(1.0, "완화적", "pos"), (2.0, "중립", "neu"), (None, "긴축적 실질금리", "warn")],
    "curve_10y2y": [(0, "역전", "warn"), (0.5, "평탄", "neu"), (None, "정상화", "pos")],
    "breakeven10y": [(2.0, "낮음", "neu"), (2.6, "안정", "pos"), (None, "기대인플레 상승", "warn")],
    "hy_oas": [(3.5, "신용 낙관", "warn"), (5.0, "보통", "neu"), (None, "신용 스트레스", "neg")],
    "vix": [(15, "안도", "pos"), (25, "보통", "neu"), (30, "경계", "warn"), (None, "공포", "neg")],
    "sp500_from_52w_high_pct": [(-20, "약세장", "neg"), (-10, "깊은 조정", "warn"), (-5, "조정", "neu"),
                                (None, "고점 근처", "pos")],
    "sentiment": [(60, "심리 위축", "warn"), (80, "보통", "neu"), (None, "양호", "pos")],
}


def badge_for(anchor_id: str, value: float | None) -> dict | None:
    rules = BADGE_RULES.get(anchor_id)
    if value is None or not rules:
        return None
    for ub, label, tone in rules:
        if ub is None or value < ub:
            return {"label": label, "tone": tone}
    return None


def initials(name_en: str) -> str:
    parts = [p for p in re.split(r"[\s\-]+", name_en) if p]
    return (parts[0][0] + parts[-1][0]).upper() if len(parts) > 1 else name_en[:2].upper()


def fmt_kst(iso_utc: str | None) -> str:
    if not iso_utc:
        return "-"
    dt = datetime.strptime(iso_utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return dt.astimezone(KST).strftime("%Y-%m-%d %H:%M KST")


def score_str(s: int | float | None) -> str:
    return fmt_score(s)


INTERNAL_WARNING_KEYS = ("대체 문장", "미검증")


def _scrub(node: Any, ids: list[str], amap: dict) -> Any:
    if isinstance(node, dict):
        near = ids + _anchor_ids_in(node)
        return {k: (scrub_legacy_marks(v, near, amap) if isinstance(v, str) else _scrub(v, near, amap))
                for k, v in node.items()}
    if isinstance(node, list):
        return [scrub_legacy_marks(v, ids, amap) if isinstance(v, str) else _scrub(v, ids, amap) for v in node]
    return node


def load_run(store: RunStore, run_date: str) -> dict[str, Any]:
    d = {name[:-5]: store.load(run_date, name, default={}) for name in RUN_FILES}
    d["run_date"] = run_date
    d["plain"] = store.load(run_date, "plain.json", default={})   # later rewrite in everyday words; cio.json stays as issued
    # runs stored before RV-04 may contain '[⚠ 미검증 수치] ...' — replace those sentences
    # with the same anchor-built fallback at render time (stored files are left untouched)
    amap = {a["anchor_id"]: Anchor.model_validate(a) for a in (d.get("anchors") or {}).get("anchors", [])}
    for k in ("r1", "r2", "r3", "cio"):
        if d.get(k):
            d[k] = _scrub(d[k], [], amap)
    return d


def heat_color(v: float) -> str:
    # -1 -> red, 0 -> neutral, +1 -> green (text value is always shown too)
    if v >= 0:
        return f"rgba(22, 163, 74, {0.12 + 0.5 * v:.2f})"
    return f"rgba(220, 38, 38, {0.12 + 0.5 * -v:.2f})"


def view_model(run: dict[str, Any], all_runs: list[dict], base: str) -> dict[str, Any]:
    cards = all_cards()
    meta = run.get("run_meta") or {}
    anchors = (run.get("anchors") or {}).get("anchors", [])
    amap = {a["anchor_id"]: a for a in anchors}
    r1 = (run.get("r1") or {}).get("outputs") or {}
    r2 = (run.get("r2") or {}).get("outputs") or {}
    r3 = (run.get("r3") or {}).get("outputs") or {}
    cio_doc = run.get("cio") or {}
    cio = cio_doc.get("output")
    stats = run.get("stats") or {}
    brief = run.get("brief") or {}
    fc = run.get("falsifier_check") or {}
    prev_date = fc.get("previous_run") or max((r["run_date"] for r in all_runs if r["run_date"] < run["run_date"]), default=None)
    usage = run.get("usage") or {}
    agents_run = bool(r1)

    for a in anchors:
        a["badge"] = badge_for(a["anchor_id"], a["value"])
        a["lines"] = card_lines(a["anchor_id"], amap)
        a["term"] = ANCHOR_TERMS.get(a["anchor_id"])
    core = [amap[i] for i in CORE_ANCHORS if i in amap]
    fed_lower = amap.get("fed_lower")

    order = sorted(r1, key=lambda a: (-r1[a]["score"], agent_ids().index(a))) if r1 else []
    agents = []
    for aid in order:
        card = cards[aid]
        o1, o3 = r1[aid], r3.get(aid)
        final = o3["final_score"] if o3 else None
        received = [(src, rb) for src, out in r2.items() for rb in out["rebuttals"] if rb["target_agent"] == aid]
        agents.append({
            "id": aid, "name_ko": card["label_ko"], "real_name": card["name_ko"],
            "name_en": f"{card['framework_ko']} · {card['name_en']} 공개 저작 기반", "lens": card["lens"],
            "initials": initials(card["name_en"]), "group": GROUPS[card.get("group", "conditional")],
            "r1": o1, "r2": r2.get(aid), "r3": o3, "received": received,
            "score_r1": o1["score"], "score_r3": final,
            "delta": (final - o1["score"]) if final is not None else None,
            "bar_score": final if final is not None else o1["score"],
            "falsifiers": (o3 or o1)["falsifiers"],
            "path": decision_path(o1, o3, r2.get(aid), amap),
            "thread": debate_thread(aid, r1, r2, r3, amap),
            "sources": card["sources"], "affiliation": card["affiliation"],
            "checks": ((run.get("r1") or {}).get("checks") or {}).get(aid, {}),
        })
    names = {a: cards[a]["label_ko"] for a in agent_ids()}

    watch = []
    for w in (cio or {}).get("watchlist", []):
        a = amap.get(w["anchor_id"])
        cur = a["value"] if a else None
        watch.append({**w, "current": a["display"] if a else "앵커 없음", "label": a["label_ko"] if a else w["anchor_id"],
                      "distance": (None if cur is None else round(w["threshold"] - cur, a["decimals"] + 1)),
                      "unit": a["unit"] if a else ""})

    matrix = None
    if stats.get("agreement"):
        ag = stats["agreement"]
        mag = [a for a in order if a in ag["agents"]]
        matrix = {"agents": mag, "rows": [[(ag["matrix"][a][b], heat_color(ag["matrix"][a][b])) for b in mag] for a in mag],
                  "rule": ag["rule"]}

    banners = []
    status = meta.get("status")
    regen = meta.get("regeneration") or None   # 같은 기준일을 새 파이프라인으로 다시 만든 회차(원본은 data/archive에 보관)
    if meta.get("backend") == "mock":
        banners.append(("danger", "테스트 데이터: mock 백엔드 결과입니다. 실제 분석이 아니며 공개용이 아닙니다."))
    if status == "data_only" or not agents_run:
        banners.append(("warn", "에이전트 미실행: 이번 회차는 데이터 전용 모드입니다(앵커 표와 반증 점검만 제공)."))
    if status in ("partial", "failed") and agents_run:
        banners.append(("warn", "부분 결과: 일부 LLM 단계가 실패했습니다. 아래 경고를 확인하세요."))
    if brief.get("status") not in ("ok", None) and agents_run:
        banners.append(("warn", f"맥락 브리프 {brief.get('status')}: {brief.get('error') or '사건 수 부족'}"))
    unverified_cons = [c for c in ((cio_doc.get("checks") or {}).get("consensus") or []) if not c["verified"]]
    if unverified_cons:
        banners.append(("warn", f"CIO 합의 {len(unverified_cons)}건이 코드 검증(지지자 4명 이상·R3 관계와 모순 없음)을 통과하지 못했습니다."))

    limits = {
        "excluded": indicators().get("excluded", []),
        "unavailable": [a for a in anchors if a["freshness"] == "unavailable"],
        "stale": [a for a in anchors if a["freshness"] == "stale"],
        # replacement details stay in run_meta / Actions summary only (RV-04)
        "warnings": [w for w in meta.get("warnings", []) if not any(k in w for k in INTERNAL_WARNING_KEYS)],
    }

    trend = [{"date": r["run_date"], "mean": (r.get("stats") or {}).get("r3", {}).get("mean")} for r in all_runs]

    md = summary_markdown(run, order, names, amap)
    asset_vm = asset_view_model(run, amap, names, all_runs)
    g = glance(cio, stats, agents, names)
    plain = brief_mod.plain_vm(cio, run.get("plain"), r1, names)
    if g and plain["headline"]:
        g["regime"], g["summary"] = plain["headline"], plain["summary"]
    all_charts = sections.charts_html(run)
    here = "" if base else f"runs/{run['run_date']}/"      # the other pages of this issue
    calv = sections.calendar_vm(run, amap, {a["id"]: a["label_ko"] for a in assets()["assets"]}, asset_vm["hz_labels"])
    wall = "-"
    if meta.get("started_at_utc") and meta.get("finished_at_utc"):
        t0 = datetime.strptime(meta["started_at_utc"], "%Y-%m-%dT%H:%M:%SZ")
        t1 = datetime.strptime(meta["finished_at_utc"], "%Y-%m-%dT%H:%M:%SZ")
        wall = f"{(t1 - t0).total_seconds() / 60:.1f}"
    vm = {
        "base": base, "run": run, "meta": meta, "anchors": anchors, "core": core, "fed_lower": fed_lower,
        "agents": agents, "names": names, "r1": r1, "r2": r2, "r3": r3, "cio": cio, "cio_checks": cio_doc.get("checks"),
        "stats": stats, "brief": brief, "fc": fc, "usage": usage, "watch": watch, "matrix": matrix,
        "banners": banners, "regen": regen, "limits": limits, "wall_minutes": wall, "agents_run": agents_run, "summary_md": md, "trend": trend,
        "generated_kst": fmt_kst(meta.get("finished_at_utc")), "run_date": run["run_date"],
        "disclaimer": DISCLAIMER, "persona_note": PERSONA_NOTE, "groups": GROUPS, "is_mock": meta.get("backend") == "mock",
        "pairing": (run.get("r2") or {}).get("pairing") or {},
        "glance": g,
        "assets_vm": asset_vm,
        "glossary": GLOSSARY,
        "debate_map": debate_map((run.get("r2") or {}).get("pairing") or {}, r1, r2, r3),
        "thr": lambda v, aid: fmt_threshold(v, amap.get(aid)),
        "alabel": lambda aid: (amap.get(aid) or {}).get("label_ko", aid),
        "dist": lambda v, aid: fmt_distance(v, amap.get(aid)),
        "kpis": sections.kpis(amap, g),
        "key_points": sections.key_points(cio, g, calv["events"], calv["scenarios"]),
        "calv": calv,
        "earn": sections.earnings_vm(amap, run.get("anchors") or {}),
        "charts": all_charts,
        "main_charts": [c for c in all_charts if 'id="chart-rates"' in c or 'id="chart-equity"' in c],
        "plain": plain, "lean": brief_mod.lean_line(asset_vm["rows"]),
        "seats": [{"id": a["id"], "short": a["name_ko"].replace(" 에이전트", ""), "score": a["bar_score"],
                   "left": round((a["bar_score"] + 5) * 10)} for a in sorted(agents, key=lambda a: -a["bar_score"])],
        "run_base": here, "record_url": here + "record.html", "data_url": here + "data.html",
        "page_kind": "index",
        "gap": issues.gap(prev_date, run["run_date"]),
        "footer_generated": footer_generated(meta, usage, wall, base),
        "fcv": brief_mod.falsifier_vm(fc, amap, names),
        "next3": brief_mod.plain_conditions(asset_vm["scenarios"], amap),
        "score": brief_mod.score_vm(asset_vm["scorecard"], asset_vm["first_due"]),
        "rounds": brief_mod.rounds_vm(all_runs, asset_vm["scorecard"], run["run_date"], names),
        "moved": [a for a in agents if a["delta"]],
        "debate_url": here + "debate.html",
        "moved_ids": [(i, lab, here + page) for page, links in MOVED.items() for i, lab in links],
    }
    vm["h"] = brief_mod.headings(vm)
    return vm


def track_x(score: int | None) -> float:
    """x position on the -5..+5 decision track (viewBox 0..680, track 60..620)."""
    return 60 + (0 if score is None else score + 5) * 56


def decision_path(o1: dict, o3: dict | None, o2: dict | None, amap: dict) -> dict:
    """Everything an agent chose, in order, joined with the run's own anchor values."""
    def anchor(aid: str) -> dict:
        a = amap.get(aid) or {}
        return {"anchor_id": aid, "label": a.get("label_ko", aid), "display": a.get("display", "앵커 없음")}

    fals = []
    for f in (o3 or o1)["falsifiers"]:
        a = anchor(f["anchor_id"])
        fals.append({**f, "label": a["label"], "current": a["display"]})
    targets = list(dict.fromkeys(rb["target_agent"] for rb in (o2 or {}).get("rebuttals", [])))
    return {
        "evidence": [{**anchor(e["anchor_id"]), "why": e["interpretation_ko"]} for e in o1["evidence"]],
        "r1_x": track_x(o1["score"]), "r3_x": track_x(o3["final_score"]) if o3 else None,
        "targets": targets, "falsifiers": fals,
    }


SENT_RE = re.compile(r"(?<=[.!?。])\s+")


def split_lead(text: str | None, n: int = 2) -> dict:
    """First n sentences shown, the rest folded behind "전체 보기"."""
    parts = [x for x in SENT_RE.split((text or "").strip()) if x]
    return {"lead": " ".join(parts[:n]), "rest": " ".join(parts[n:])}


VERDICT_TONE = {"수용": "pos", "부분 수용": "warn", "불수용": "neg"}


def debate_thread(aid: str, r1: dict, r2: dict, r3: dict, amap: dict) -> dict:
    """Claim-centred view of one agent's debate: each R1 claim with the rebuttals it
    received (and, when R3 recorded them, how each was answered), the rebuttals the
    agent sent (with the target claim's text) and the R3 conclusion."""
    o1, o3 = r1[aid], r3.get(aid) or {}
    responses = {(x["from_agent"], x["claim_id"]): x for x in o3.get("responses", []) or []}
    claim_no = {c["claim_id"]: i + 1 for i, c in enumerate(o1["claims"])}
    claims = [{"no": i + 1, "claim_id": c["claim_id"], "text": c["text_ko"], "rebuttals": []}
              for i, c in enumerate(o1["claims"])]
    orphan = []
    for src in r1:
        for rb in (r2.get(src) or {}).get("rebuttals", []):
            if rb["target_agent"] != aid:
                continue
            resp = responses.get((src, rb["target_claim_id"]))
            item = {"from": src, **split_lead(rb["argument_ko"]),
                    "evidence": [(amap.get(x) or {}).get("label_ko", x) for x in rb["evidence_anchor_ids"]],
                    "response": ({"verdict": resp["verdict"], "note": resp["note_ko"],
                                  "tone": VERDICT_TONE.get(resp["verdict"], "neu")} if resp else None)}
            if rb["target_claim_id"] in claim_no:
                claims[claim_no[rb["target_claim_id"]] - 1]["rebuttals"].append(item)
            else:
                orphan.append(item)
    sent = []
    for rb in (r2.get(aid) or {}).get("rebuttals", []):
        tgt = rb["target_agent"]
        tclaims = {c["claim_id"]: (i + 1, c["text_ko"]) for i, c in enumerate((r1.get(tgt) or {}).get("claims", []))}
        no, ttext = tclaims.get(rb["target_claim_id"], (None, ""))
        sent.append({"to": tgt, "target_no": no, "target_text": ttext, **split_lead(rb["argument_ko"])})
    received_n = sum(len(c["rebuttals"]) for c in claims) + len(orphan)
    return {"claims": claims, "orphan": orphan, "sent": sent,
            "concessions": (r2.get(aid) or {}).get("concessions_ko", []),
            "received_n": received_n, "has_responses": "responses" in o3,
            "r3": split_lead(o3.get("reason_ko"), 2) if o3 else None,
            "thesis": split_lead(o1["core_thesis_ko"], 2)}


def debate_map(pairing: dict, r1: dict, r2: dict, r3: dict) -> list[dict]:
    """Who rebutted whom (claim numbers) per R2 pair, with each side's score move."""
    ranked = pairing.get("ranked") or []
    if not ranked:
        return []
    n = len(ranked)
    groups = [[ranked[i], ranked[n - 1 - i]] for i in range(n // 2)]
    if pairing.get("median_agent"):
        groups.append([pairing["median_agent"]])

    def score(a):
        s1 = r1[a]["score"] if a in r1 else None
        s3 = r3[a]["final_score"] if a in r3 else None
        return {"agent": a, "r1": s1, "r3": s3, "moved": s1 is not None and s3 is not None and s1 != s3}

    out = []
    for g in groups:
        edges = []
        for src in g:
            by_target: dict[str, list[int]] = {}
            for rb in (r2.get(src) or {}).get("rebuttals", []):
                nos = [i + 1 for i, c in enumerate((r1.get(rb["target_agent"]) or {}).get("claims", []))
                       if c["claim_id"] == rb["target_claim_id"]]
                by_target.setdefault(rb["target_agent"], []).extend(nos)
            for tgt, nos in by_target.items():
                edges.append({"src": src, "tgt": tgt, "claims": sorted(set(nos))})
        out.append({"members": [score(a) for a in g], "edges": edges, "median": len(g) == 1})
    return out


VIEW_TONE = {"확대": "pos", "중립": "neu", "축소": "neg", "기권": "abs", "판단 보류": "abs"}
OP_KO = {">": "초과", "<": "미만", ">=": "이상", "<=": "이하"}


HZ_SHORT = {"short": "단기", "mid": "중기"}


def _trigger_text(t: dict, amap: dict) -> dict:
    a = amap.get(t["anchor_id"]) or {}
    return {"label": a.get("label_ko", t["anchor_id"]), "op": OP_KO.get(t["op"], t["op"]),
            "threshold": fmt_threshold(t["threshold"], a or None),
            "current": a.get("display", "앵커 없음"), "anchor_id": t["anchor_id"], "raw_threshold": t["threshold"]}


def asset_view_model(run: dict, amap: dict, names: dict, all_runs: list[dict]) -> dict:
    """Everything the asset-class sections need, from stored outputs and code statistics only."""
    cfg = assets()
    hz_labels = {k: v["label_ko"] for k, v in cfg["horizons"].items()}
    r1 = (run.get("r1") or {}).get("outputs") or {}
    r3 = (run.get("r3") or {}).get("outputs") or {}
    cio = (run.get("cio") or {}).get("output") or {}
    dist = (run.get("stats") or {}).get("assets") or {}
    calls = {(c["asset"], c["horizon"]): c for c in cio.get("asset_calls", []) or []}
    has = bool(dist) and bool(calls)
    rows, details, scenarios = [], [], []
    for spec in cfg["assets"]:
        aid = spec["id"]
        cur = amap.get(spec["anchor_id"]) or {}
        row = {"id": aid, "label": spec["label_ko"], "meaning": spec["meaning_ko"],
               "current": cur.get("display"), "current_label": cur.get("label_ko"), "horizons": []}
        for h in ("short", "mid"):
            d = (dist.get(aid) or {}).get(h) or {"counts": {"확대": 0, "중립": 0, "축소": 0}, "abstain": 0,
                                                 "voters": 0, "enough": False, "plurality": None, "by_agent": {}}
            c = calls.get((aid, h))
            v = d["voters"] or 1
            row["horizons"].append({
                "h": h, "label": hz_labels[h], "counts": d["counts"], "abstain": d["abstain"], "voters": d["voters"],
                "enough": d["enough"], "plurality": d["plurality"],
                "widths": {k: round(100 * n / v, 1) for k, n in d["counts"].items()},
                "call": c["view"] if c else None, "tone": VIEW_TONE.get(c["view"]) if c else None,
                "rationale": c["rationale_ko"] if c else None,
                "differs": bool(c and d["plurality"] and c["view"] != d["plurality"]),
                "majority_note": c.get("majority_note_ko") if c else None,
                "trigger": ({**_trigger_text(c["trigger"], amap), "new_view": c["trigger"]["new_view"],
                             "meaning": c["trigger"]["meaning_ko"]} if c else None)})
            if c:
                scenarios.append({"asset": spec["label_ko"], "horizon": hz_labels[h], "short": HZ_SHORT[h], "view": c["view"],
                                  **_trigger_text(c["trigger"], amap), "new_view": c["trigger"]["new_view"],
                                  "meaning": c["trigger"]["meaning_ko"]})
        rows.append(row)
        agents_rows = []
        for agent, out in r3.items():
            by_h = {v["horizon"]: v for v in out.get("asset_views", []) or [] if v["asset"] == aid}
            r1_by_h = {v["horizon"]: v for v in (r1.get(agent) or {}).get("asset_views", []) or [] if v["asset"] == aid}
            if not by_h:
                continue
            cells = []
            for h in ("short", "mid"):
                v = by_h.get(h)
                if not v:
                    continue
                before = (r1_by_h.get(h) or {}).get("view")
                cells.append({"h": h, "label": hz_labels[h], "view": v["view"], "tone": VIEW_TONE[v["view"]],
                              "confidence": v["confidence"], "rationale": v["rationale_ko"],
                              "evidence": [(amap.get(x) or {}).get("label_ko", x) for x in v["evidence_anchor_ids"]],
                              "falsifier": ({**_trigger_text(v["falsifier"], amap), "meaning": v["falsifier"]["meaning_ko"]}
                                            if v.get("falsifier") else None),
                              "changed_from": before if before and before != v["view"] else None})
            agents_rows.append({"agent": agent, "name": names.get(agent, agent), "cells": cells})
        details.append({"id": aid, "label": spec["label_ko"], "agents": agents_rows})
    # week over week: committee calls vs the previous run that has calls
    prev = [r for r in all_runs if r["run_date"] < run["run_date"]
            and ((r.get("cio") or {}).get("output") or {}).get("asset_calls")]
    wow = None
    if prev:
        p = prev[-1]
        pcalls = {(c["asset"], c["horizon"]): c["view"] for c in p["cio"]["output"]["asset_calls"]}
        changes = [{"asset": next(s_["label_ko"] for s_ in cfg["assets"] if s_["id"] == a), "horizon": hz_labels[h], "short": HZ_SHORT[h], "id": (a, h),
                    "before": pcalls.get((a, h)), "after": c["view"]}
                   for (a, h), c in calls.items() if pcalls.get((a, h)) and pcalls[(a, h)] != c["view"]]
        before = {c["id"]: c["before"] for c in changes}
        for row in rows:
            for hz in row["horizons"]:
                hz["before"] = before.get((row["id"], hz["h"]))
        wow = {"prev_date": p["run_date"], "gap": issues.gap(p["run_date"], run["run_date"]), "changes": changes}
    fc = run.get("falsifier_check") or {}
    triggered = [i for i in fc.get("items", []) if i.get("status") == "triggered"]
    sc = run.get("scorecard") or {}
    weeks = {k: v["score_weeks"] for k, v in cfg["horizons"].items()}
    first_due = None
    if not sc.get("scored"):
        base = sc.get("next_due") or {}
        if has and not any(base.values()):
            rd = datetime.strptime(run["run_date"], "%Y-%m-%d")
            base = {h: (rd + timedelta(weeks=w)).strftime("%Y-%m-%d") for h, w in weeks.items()}
        first_due = base if any(base.values()) else None
    return {"has": has, "rows": rows, "details": details, "scenarios": scenarios, "wow": wow,
            "triggered": triggered, "fc_prev": fc.get("previous_run"), "hz_labels": hz_labels,
            "scorecard": sc, "first_due": first_due, "names": names, "min_voters": cfg.get("min_voters", 3)}


def summary_markdown(run: dict, order: list[str], names: dict, amap: dict) -> str:
    stats = run.get("stats") or {}
    cio = (run.get("cio") or {}).get("output")
    pl = brief_mod.plain_vm(cio, run.get("plain"), {}, names)
    lines = [f"# 미국 시장 7인 AI 에이전트 주간 브리핑 ({run['run_date']})", ""]
    if cio:
        lines += [f"**결론**: {pl['headline']}", pl["summary"], ""]
    if stats.get("r3", {}).get("mean") is not None:
        s = stats["r3"]
        lines.append(f"위원회 R3 평균 {s['mean']:+.2f} · 중앙값 {s['median']:+.1f} · 표준편차 {s['stdev']:.2f} "
                     f"({stats.get('stance_label_ko', '')})")
    for a in order:
        r3 = ((run.get("r3") or {}).get("outputs") or {}).get(a)
        r1 = ((run.get("r1") or {}).get("outputs") or {}).get(a)
        if r1:
            lines.append(f"- {names[a]}: R1 {score_str(r1['score'])} → R3 {score_str(r3['final_score'])}" if r3 else
                         f"- {names[a]}: R1 {score_str(r1['score'])}")
    lines += ["", "## 앵커"]
    for aid in CORE_ANCHORS:
        if aid in amap:
            a = amap[aid]
            lines.append(f"- {a['label_ko']}: {a['display']} ({a['obs_date']})")
    if cio:
        lines += ["", "## 합의"] + [f"- {c['title_ko']}: {c['detail_ko']}" for c in cio["consensus"]]
        lines += ["", "## 충돌"] + [f"- {c['axis_title_ko']}: {c['detail_ko']}" for c in cio["conflicts"]]
    lines += ["", f"_{DISCLAIMER}_"]
    return "\n".join(lines)


def env(fund_site: bool = False) -> Environment:
    e = Environment(loader=FileSystemLoader(str(HERE / "templates")), autoescape=select_autoescape(["html", "j2"]),
                    trim_blocks=True, lstrip_blocks=True)
    e.filters["score"] = score_str
    e.filters["opko"] = lambda op: OP_KO.get(op, op)
    e.filters["plain2s"] = lambda v: fmt_plain(v, 2, signed=True)
    e.filters["kst"] = fmt_kst
    e.filters["bound"] = lambda v: f"{float(v):g}".replace("-", "\u2212")
    e.filters["thousands"] = lambda v: "-" if v is None else (f"{v:,}" if isinstance(v, int) else str(v))
    e.filters["names_of"] = lambda ids, names: ", ".join(names.get(i, i) for i in ids)
    e.filters["pct"] = lambda v: "-" if v is None else f"{abs(v) / 5 * 50:.1f}%"
    e.globals["now_kst"] = lambda: datetime.now(KST).strftime("%Y-%m-%d %H:%M KST")
    # 정적 파일 캐시 무효화: 내용이 바뀌면 ?v= 값이 바뀐다(GitHub Pages max-age=600)
    import hashlib
    e.globals["asset_v"] = {n: hashlib.sha1((HERE / "static" / n).read_bytes()).hexdigest()[:8]
                            for n in ("site.css", "app.js", "fund.js")}
    e.globals["fund_site"] = fund_site
    e.globals["ru_head"] = ui.head
    e.globals["ru_header"] = ui.site_header()
    e.globals["ru_footer"] = lambda generated="", fund=False: ui.site_footer(FUND_SOURCES if fund else SOURCES_HTML, FUND_DISCLAIMER if fund else DISCLAIMER, generated or
                                                                  "<p>정적 페이지 · 매주 토요일 자동 발행</p>")
    return e


def footer_generated(meta: dict, usage: dict, wall: str, base: str) -> str:
    t = usage.get("totals") or {}
    parts = [f"생성 {html.escape(fmt_kst(meta.get('finished_at_utc')))}",
             f"백엔드 {html.escape(str(meta.get('backend')))} · 상태 {html.escape(str(meta.get('status')))}",
             f"커밋 <code>{html.escape((meta.get('commit_sha') or 'unknown')[:12])}</code>"]
    if t.get("calls"):
        cost = f"${t['cost_usd']:.2f}" if t.get("cost_usd") is not None else "추정 불가"
        parts.append(f"LLM 호출 {t['calls']}회 · 추정 비용 {cost} · 실행 {html.escape(wall)}분 · "
                     f'<a href="{base}methodology.html#m-usage">호출별 상세</a>')
    else:
        parts.append("LLM 호출 없음(데이터 전용)")
    return "".join(f"<p>{p}</p>" for p in parts)


def agent_history(agent: str, runs: list[dict]) -> dict:
    """One agent's final (R3) asset views per run date (YYYY-MM-DD), joined with scored outcomes."""
    cfg = assets()
    card = all_cards()[agent]
    hz = {k: v["label_ko"] for k, v in cfg["horizons"].items()}
    latest_sc = (runs[-1].get("scorecard") or {}) if runs else {}
    scored = {(r["run_date"], r["asset"], r["horizon"]): r for r in latest_sc.get("scored", []) if r["owner"] == agent}
    dates, rows = [], []
    for r in runs:
        out = ((r.get("r3") or {}).get("outputs") or {}).get(agent) or {}
        if out.get("asset_views"):
            dates.append(r["run_date"])
    anchor_maps = {r["run_date"]: {a["anchor_id"]: a for a in (r.get("anchors") or {}).get("anchors", [])} for r in runs}
    for spec in cfg["assets"]:
        for h in ("short", "mid"):
            by_date = {}
            for r in runs:
                if r["run_date"] not in dates:
                    continue
                amap = anchor_maps[r["run_date"]]
                for v in ((r.get("r3") or {}).get("outputs") or {}).get(agent, {}).get("asset_views", []):
                    if v["asset"] == spec["id"] and v["horizon"] == h:
                        sc = scored.get((r["run_date"], spec["id"], h))
                        f = v.get("falsifier")
                        by_date[r["run_date"]] = {
                            "view": v["view"], "tone": VIEW_TONE[v["view"]], "confidence": v["confidence"],
                            "rationale": v["rationale_ko"],
                            "evidence": [(amap.get(x) or {}).get("label_ko", x) for x in v["evidence_anchor_ids"]],
                            "falsifier": ("{label} {threshold} {op}".format(**_trigger_text(f, amap))) if f else None,
                            "hit": sc["hit"] if sc else None, "realised": sc["realised"] if sc else None,
                            "scored_window": f"{sc['start_date']}~{sc['end_date']}" if sc else None}
            rows.append({"label": f"{spec['label_ko']} · {hz[h]}", "by_date": by_date,
                         "cells": [by_date.get(d) for d in dates]})
    return {"id": agent, "label": card["label_ko"], "framework": card["framework_ko"], "name_en": card["name_en"],
            "name_ko": card["name_ko"], "dates": dates, "rows": rows,
            "score": latest_sc.get("by_owner", {}).get(agent)}


def site_url() -> str:
    u = str(settings().get("site_url") or "")
    return u if not u or u.endswith("/") else u + "/"


def share_meta(vm: dict, image_path: Path, rel_url: str) -> dict:
    """og/meta fields for a run page; the image is drawn from the same stored data."""
    g = vm.get("glance") or {}
    ok = render_og(image_path, vm["run_date"], g.get("regime"), g.get("summary"), g.get("mean"), g.get("stance"),
                   [d["score"] for d in g.get("dots", [])])
    desc = g.get("summary") or "FRED 거시 데이터 기반 주간 미국 시장 브리핑(데이터 전용 회차). 투자 권유 아님."
    title = f"{g['regime']} · {vm['run_date']}" if g.get("regime") else f"미국 시장 주간 브리핑 · {vm['run_date']}"
    if "투자 권유" not in desc:
        desc += " (투자 권유 아님)"
    return {"page_description": desc, "og_title": title,
            "page_url": site_url() + rel_url,
            "og_image": (site_url() + rel_url.rsplit("index.html", 1)[0] + "og.png") if ok else None}


# ------------------------------------------------------------------ text tidy (RV-05)
_MINUS_RE = re.compile(r"(?<![\w\-\u2212./:])-(?=\d)")


def badge_rules_display(latest: dict | None) -> dict[str, list[tuple[str | None, str, str]]]:
    """Badge-rule bounds in each anchor's unit and precision (RV-05: the same format function as thresholds)."""
    meta: dict[str, dict] = {x["key"]: {"anchor_id": x["key"], "unit": x.get("unit", ""), "decimals": x.get("decimals", 2)}
                             for x in indicators()["series"]}
    for a in (((latest or {}).get("anchors") or {}).get("anchors") or []):
        meta[a["anchor_id"]] = a
    def bound(ub: float, aid: str) -> str:
        t = fmt_threshold(ub, meta.get(aid))
        # unitless index bounds (sentiment 60.0) drop the .0; bounds with a unit keep the anchor's precision
        return re.sub(r"\.0+$", "", t) if re.fullmatch(r"[\u2212+]?[\d,]+\.0+", t) else t
    return {aid: [(bound(ub, aid) if ub is not None else None, label, tone) for ub, label, tone in rules]
            for aid, rules in BADGE_RULES.items()}


def tidy_text(page: str) -> str:
    """ASCII hyphen used as a minus sign in visible text (LLM prose, threshold text) -> U+2212.
    Markup, attributes, <script> and <style> are left untouched."""
    out, skip = [], False
    for part in re.split(r"(<[^>]+>)", page):
        if part.startswith("<"):
            tag = re.match(r"</?([a-zA-Z0-9]+)", part)
            name = tag.group(1).lower() if tag else ""
            if name in ("script", "style"):
                skip = not part.startswith("</")
            out.append(part)
        else:
            out.append(part if skip else _MINUS_RE.sub("\u2212", part))
    return "".join(out)


def _write_html(path: Path, page: str, encoding: str = "utf-8") -> None:
    path.write_text(tidy_text(page), encoding=encoding)


def build_site(store: RunStore, out: Path, fund_dir: Path | None = None, week: dict | None = None) -> list[Path]:
    """week: council.weekly.page.load()의 결과. 없으면 위원회 분석이 첫 화면이 된다."""
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    (out / "static").mkdir(parents=True)
    for f in (HERE / "static").iterdir():
        shutil.copy2(f, out / "static" / f.name)
    (out / ".nojekyll").write_text("")
    ui.copy_assets(out)
    from council.fund import page as fund_page
    fund = fund_page.load(fund_dir) if fund_dir else None
    e = env(bool(fund))
    dates = store.list_runs()
    runs = [load_run(store, d) for d in dates]
    pages: list[Path] = []
    latest = runs[-1] if runs else None
    if latest:
        vm = view_model(latest, runs, base="")
        vm.update(share_meta(vm, out / "og.png", ""))
        p = out / "index.html"
        _write_html(p, brief_mod.gloss(e.get_template("index.html.j2").render(**vm)), encoding="utf-8")
        pages.append(p)
    else:
        p = out / "index.html"
        _write_html(p, e.get_template("empty.html.j2").render(base="", run_base="", disclaimer=DISCLAIMER), encoding="utf-8")
        pages.append(p)
    for r in runs:
        vm = view_model(r, runs, base="../../")
        d = out / "runs" / r["run_date"]
        vm.update(share_meta(vm, d / "og.png", f"runs/{r['run_date']}/index.html"))
        d.mkdir(parents=True, exist_ok=True)
        _write_html((d / "index.html"), brief_mod.gloss(e.get_template("index.html.j2").render(**vm)), encoding="utf-8")
        pages.append(d / "index.html")
        dvm = {**vm, "page_kind": "debate", "page_url": site_url() + f"runs/{r['run_date']}/debate.html"}
        _write_html((d / "debate.html"), e.get_template("debate.html.j2").render(**dvm), encoding="utf-8")
        pages.append(d / "debate.html")
        for kind in ("record", "data"):
            kvm = {**vm, "page_kind": kind, "page_url": site_url() + f"runs/{r['run_date']}/{kind}.html"}
            _write_html(d / f"{kind}.html", brief_mod.gloss(e.get_template(f"{kind}.html.j2").render(**kvm)), encoding="utf-8")
            pages.append(d / f"{kind}.html")
        data_dir = out / "data" / "runs" / r["run_date"]
        data_dir.mkdir(parents=True, exist_ok=True)
        for name in RUN_FILES:
            src = store.run_dir(r["run_date"]) / name
            if src.exists():
                shutil.copy2(src, data_dir / name)
    arch = [{"date": r["run_date"], "status": (r.get("run_meta") or {}).get("status"),
             "backend": (r.get("run_meta") or {}).get("backend"),
             "mean": (r.get("stats") or {}).get("r3", {}).get("mean"),
             "median": (r.get("stats") or {}).get("r3", {}).get("median"),
             "regime": ((r.get("cio") or {}).get("output") or {}).get("regime_label_ko")} for r in reversed(runs)]
    last = f"runs/{latest['run_date']}/" if latest else ""
    common = {"base": "", "run_base": last, "disclaimer": DISCLAIMER, "latest": latest, "persona_note": PERSONA_NOTE}
    write_latest_json(out, latest, runs)
    p = out / "archive.html"
    _write_html(p, e.get_template("archive.html.j2").render(page_kind="archive", runs=archive_rows(arch), chart=trend_svg(list(reversed(arch))),
                                                         page_url=site_url() + "archive.html", **common),
                 encoding="utf-8")
    pages.append(p)
    for agent in agent_ids():
        ag = agent_history(agent, runs)
        p = out / "agents" / f"{agent}.html"
        p.parent.mkdir(parents=True, exist_ok=True)
        _write_html(p, e.get_template("agent.html.j2").render(ag=ag, base="../", run_base="../" + last, disclaimer=DISCLAIMER,
                                                           page_url=site_url() + f"agents/{agent}.html",
                                                           og_title=f"{ag['label']} 판단 기록"), encoding="utf-8")
        pages.append(p)
    p = out / "methodology.html"
    _write_html(p, e.get_template("methodology.html.j2").render(page_kind="methodology",
        cards=[all_cards()[a] for a in agent_ids()], series=indicators()["series"],
        excluded=indicators().get("excluded", []), badge_rules=badge_rules_display(latest), settings=settings(),
        groups=GROUPS, glossary=GLOSSARY, assets_cfg=assets(), usage=(latest or {}).get("usage") or {},
        usage_date=(latest or {}).get("run_date"), near=brief_mod.near_display((latest or {}).get("anchors") or {}), page_url=site_url() + "methodology.html", **common),
        encoding="utf-8")
    pages.append(p)
    if fund:
        pages += build_fund(e, fund, fund_dir, out, last, week)
    return pages


def build_fund(e: Environment, fund: dict, fund_dir: Path, out: Path, last: str, week: dict | None = None) -> list[Path]:
    """주간 보고서(첫 화면), 경제지표, 위원회 분석과 그 아래 화면. 토론형 시절 페이지는 runs/, agents/, archive.html에 그대로 있다."""
    from council.fund import page as fp
    from council.weekly import indicators
    from council.weekly import page as wp
    v, doc = fp.view(fund), fund["doc"]
    old = [(i, f"{last}{page}#{i}") for page, links in MOVED.items() for i, _ in links] + [(i, f"{last}index.html#{i}") for i in ("sec-glance", "sec-debate", "sec-next", "sec-assets")]
    old = (old if last else []) + [(i, f"council.html#{i}") for i in ("sec-mix", "sec-why", "sec-how", "sec-members", "sec-change", "sec-perf")]
    gen = lambda t: f"<p>{html.escape(fmt_kst(t))}</p><p>매주 토요일</p>"  # noqa: E731
    common = {"run_base": last, "fund_page": True, "last_old": last}
    made = []

    def page(name: str, tpl: str, kind: str, base: str = "", **ctx) -> None:
        p = out / name
        p.parent.mkdir(parents=True, exist_ok=True)
        _write_html(p, e.get_template(f"{tpl}.html.j2").render(page_kind=kind, base=base, page_url=site_url() + ("" if name == "index.html" else name), **{**common, **ctx}), encoding="utf-8")
        made.append(p)

    w = None
    if week:
        w = wp.views_vm(week["views"][max(week["views"])]) if week["views"] else None
        for d in week["docs"]:
            r, new = wp.report_vm(d), d is week["docs"][-1]
            c = {**r, "council": wp.views_vm(week["views"].get(d["run_date"])) if new else None, "jump": wp.report_jump(r), "footer_generated": gen(d["finished_at_utc"]), "old_links": old,
                 "og_title": r["t"]["headline_ko"], "page_description": r["t"]["lead_ko"]}
            (out / "data" / "reports").mkdir(parents=True, exist_ok=True)
            (out / "data" / "reports" / f"{d['run_date']}.json").write_text(json.dumps({k: d[k] for k in ("run_date", "text", "rows", "brief", "events")}, ensure_ascii=False), encoding="utf-8")
            page(f"w/{d['run_date']}.html", "weekly", "history", "../", is_latest=False, **c)
            if new:
                page("index.html", "weekly", "index", is_latest=True, **c)
                (out / "latest.json").write_text(json.dumps(wp.latest_json(r, site_url(), published_kst(d)), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        page("explore.html", "explore", "explore", xp=indicators.dump(indicators.payload(week["ind"])), jump=[("xp", "비교 차트"), ("sec-all", "전체 지표")], footer_generated=gen(week["docs"][-1]["finished_at_utc"]),
             og_title="미국 경제지표", page_description="S&P 500과 금리, 물가, 고용, 신용을 2006년부터 나란히 봅니다.")
    since = next((d["committee"]["decided_on"] for d in fund["docs"] if d.get("report")), None)
    ctx = {**v, "w": w, "bt": fp.backtest_vm(), "footer_generated": gen(doc["finished_at_utc"]), "report_since": since, "reports": wp.history_vm(week) if week else [], "og_title": v["headline"],
           "page_description": "AI 위원 7명이 같은 주간 보고서를 읽고 각자 해석합니다. 투자 권유 아님."}
    for kind, tpl in (("council", "council"), ("members", "fund_members"), ("performance", "fund_performance"), ("rules", "fund_rules"), ("history", "fund_history")):
        page(f"{kind}.html", tpl, kind, jump=fp.jump(kind, {**ctx}), **ctx)
    if not week:
        page("index.html", "council", "council", jump=fp.jump("council", ctx), old_links=[x for x in old if not x[1].startswith("council.html")], **ctx)
        (out / "latest.json").write_text(json.dumps(fp.latest_json(v, site_url(), published_kst(doc)), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    shutil.copytree(fund_dir, out / "data" / "fund", dirs_exist_ok=True)
    return made


def published_kst(meta: dict) -> str | None:
    """KST calendar date the run finished (the hub's "마지막 갱신")."""
    t = meta.get("finished_at_utc")
    return fmt_kst(t)[:10] if t else None


def write_latest_json(out: Path, latest: dict | None, runs: list[dict] | None = None) -> None:
    """Hub card data (RV-18): title, date, one-line summary, link. Mock runs are never described as real."""
    url = site_url()
    if latest is None:
        d = {"title": "아직 발행된 회차가 없습니다", "url": url, "date": None, "label": "미국 · 7인 AI 에이전트 위원회",
             "summary": ""}
    else:
        meta = latest.get("run_meta") or {}
        cio = (latest.get("cio") or {}).get("output") or {}
        head = brief_mod.plain_vm(cio, latest.get("plain"), {}, {})["headline"]
        title = f"미국 시장 주간 브리핑: {head}" if cio else "미국 시장 주간 브리핑(데이터 전용 회차)"
        if meta.get("backend") == "mock":
            title = "테스트 데이터(mock) — 공개용 아님"
        d = {"title": title, "date": latest["run_date"], "label": "미국 · 7인 AI 에이전트 위원회",
             "summary": cio.get("one_line_summary_ko", "지표·일정·반증 점검만 제공하는 회차"), "url": url,
             "status": meta.get("status"), "published": published_kst(meta)}
        if meta.get("backend") != "mock":
            d.update(brief_mod.latest_extras(view_model(latest, runs or [latest], base="")))
    (out / "latest.json").write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def archive_rows(arch: list[dict]) -> list[dict]:
    """Issues plus the Saturdays without one, newest first."""
    miss = [{**m, "missing": True} for m in issues.missing([r["date"] for r in arch])]
    return sorted([*arch, *miss], key=lambda r: r["date"], reverse=True)


def trend_svg(points: list[dict]) -> str:
    pts = [(p["date"], p["mean"]) for p in points if p["mean"] is not None]
    w, h, pad = 640, 160, 28
    if not pts:
        return ('<svg viewBox="0 0 640 60" role="img" aria-label="평균 점수 추이 데이터 없음">'
                '<text x="10" y="35">아직 에이전트 회차가 없습니다.</text></svg>')
    n = len(pts)
    def x(i): return pad + (w - 2 * pad) * (i / (n - 1) if n > 1 else 0.5)
    def y(v): return pad + (h - 2 * pad) * (5 - v) / 10
    path = " ".join(f"{'M' if i == 0 else 'L'}{x(i):.1f},{y(v):.1f}" for i, (_, v) in enumerate(pts))
    dots = "".join(f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="4"><title>{html.escape(d)}: {v:+.2f}</title></circle>'
                   f'<text x="{x(i):.1f}" y="{y(v) - 8:.1f}" text-anchor="middle" class="svg-val">{v:+.2f}</text>'
                   for i, (d, v) in enumerate(pts))
    return (f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="위원회 평균 점수 추이" class="trend">'
            f'<line x1="{pad}" x2="{w - pad}" y1="{y(0):.1f}" y2="{y(0):.1f}" class="zero"/>'
            f'<text x="2" y="{y(5) + 4:.1f}" class="svg-axis">+5</text><text x="6" y="{y(0) + 4:.1f}" class="svg-axis">0</text>'
            f'<text x="2" y="{y(-5) + 4:.1f}" class="svg-axis">-5</text>'
            f'<path d="{path}" class="line"/>{dots}</svg>')


# ------------------------------------------------------------------ structure check
# RV-12 page order (top-level sections of the index page, in this DOM order)
ORDER_IDS = ["sec-glance", "sec-why", "sec-debate", "sec-next", "sec-calendar", "sec-assets", "sec-more"]
REQUIRED_IDS = ["site-header", "report-head", "summary-md", *ORDER_IDS, "sec-triggers", "sec-wow", "sec-cio", "site-footer", "disclaimer"]
# sections that moved to runs/<date>/debate.html; the issue page keeps a link with the old id so old #anchors still land
DEBATE_LINKS = [("sec-spectrum", "위원 7명 점수"), ("sec-crosscheck", "합의와 충돌 전체"), ("sec-asset-detail", "위원별 자산군 판단"),
                ("sec-agent-detail", "위원별 주장과 근거"), ("sec-debate-map", "누가 누구를 반박했나"),
                ("sec-compare", "토론 전문"), ("sec-matrix", "의견 일치표")]
RECORD_LINKS = [("sec-review", "지난 조건 점검"), ("sec-falsifier-check", "조건별 결과"), ("sec-scorecard", "적중 기록")]
DATA_LINKS = [("sec-charts", "차트"), ("sec-earnings", "이익과 밸류에이션"), ("sec-anchors", "거시 지표"),
              ("sec-appendix", "뉴스와 한계"), ("sec-brief", "뉴스 맥락"), ("sec-limits", "데이터 한계")]
MOVED = {"debate.html": DEBATE_LINKS, "record.html": RECORD_LINKS, "data.html": DATA_LINKS}
RECORD_IDS = ["site-header", "report-head", *[i for i, _ in RECORD_LINKS], "site-footer", "disclaimer"]
DATA_IDS = ["site-header", "report-head", *[i for i, _ in DATA_LINKS], "site-footer", "disclaimer"]
DEBATE_IDS = ["site-header", "report-head", *[i for i, _ in DEBATE_LINKS], "site-footer", "disclaimer"]


class _IdText(HTMLParser):
    def __init__(self, ids: list[str]):
        super().__init__()
        self.ids = set(ids)
        self.stack: list[tuple[str, str | None]] = []
        self.text: dict[str, list[str]] = {i: [] for i in ids}
        self.found: set[str] = set()
        self.order: list[str] = []
        self.meta_viewport = False
        self.lang = None
    VOID = {"br", "img", "meta", "link", "input", "hr", "source", "area", "col", "embed", "wbr", "circle", "line", "path"}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html":
            self.lang = a.get("lang")
        if tag == "meta" and a.get("name") == "viewport":
            self.meta_viewport = True
        if tag in self.VOID:
            return
        i = a.get("id")
        if i in self.ids:
            self.found.add(i)
            self.order.append(i)
        self.stack.append((tag, i))

    def handle_startendtag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and a.get("name") == "viewport":
            self.meta_viewport = True
        if a.get("id") in self.ids:
            self.found.add(a["id"])

    def handle_endtag(self, tag):
        if tag in self.VOID:
            return
        for k in range(len(self.stack) - 1, -1, -1):
            if self.stack[k][0] == tag:
                del self.stack[k:]
                break

    def handle_data(self, data):
        if data.strip():
            for _, i in self.stack:
                if i in self.ids:
                    self.text[i].append(data.strip())


def check_page(path: Path, required: list[str]) -> list[str]:
    p = _IdText(required)
    p.feed(path.read_text(encoding="utf-8"))
    probs = [f"{path.name}: missing #{i}" for i in required if i not in p.found]
    probs += [f"{path.name}: #{i} is empty" for i in required if i in p.found
              and len(" ".join(p.text[i])) < 10]
    seq = [i for i in p.order if i in ORDER_IDS]
    if set(ORDER_IDS) <= set(seq) and seq != ORDER_IDS:
        probs.append(f"{path.name}: section order {seq} != {ORDER_IDS} (RV-12)")
    if not p.meta_viewport:
        probs.append(f"{path.name}: missing viewport meta")
    if p.lang != "ko":
        probs.append(f"{path.name}: html lang is not ko")
    return probs


# ------------------------------------------------------------------ rendered-output checks (RV-05, RV-14)
_NUM_BAD = [re.compile(r"(?<![\w\-])-\d"),                                          # ASCII hyphen as minus
            re.compile(r"(?<![\d.,\-/A-Za-z])\d{5,}(?:\.\d+)?(?![\d\-/A-Za-z])")]  # 240000 without separators
MAIN_IDS = ["sec-glance", "sec-why", "sec-next", "sec-more", "sec-review", "sec-calendar", "sec-assets", "sec-asset-detail", "sec-charts", "sec-earnings",
            "sec-anchors", "sec-debate"]


def _visible(fragment: str) -> str:
    fragment = re.sub(r"<(script|style)\b[\s\S]*?</\1>", " ", fragment)
    fragment = re.sub(r'<div class="ru-sr">[\s\S]*?</div>', " ", fragment)
    return html.unescape(re.sub(r"<[^>]+>", " ", fragment))


_BARE_DOT0 = re.compile(r"(?<![\d.,])\d+\.0(?![\d%A-Za-z가-힣])")   # 240000.0, 4.0 with no unit


def number_render_problems(page: str, name: str = "index.html", allowed: set[str] | None = None) -> list[str]:
    """allowed: anchor display strings (an anchor shown at its configured precision, e.g. sentiment 48.0)."""
    text = _visible(page)
    for a in sorted(allowed or (), key=len, reverse=True):
        text = text.replace(a, " ")
    hits = [m.group(0) for rx in _NUM_BAD for m in rx.finditer(text)]
    # numeric table cells keep a fixed precision per column (e.g. seconds 9.0); prose and labels may not end in a bare .0
    prose = _visible(re.sub(r'<td class="num">.*?</td>', " ", page, flags=re.S))
    for a in sorted(allowed or (), key=len, reverse=True):
        prose = prose.replace(a, " ")
    hits += [m.group(0) for m in _BARE_DOT0.finditer(prose)]
    return [f"{name}: unformatted numbers in rendered text {hits[:5]} (RV-05)"] if hits else []


def style_render_problems(page: str, name: str = "index.html") -> list[str]:
    """Rendered word frequency: each main section and each appendix paragraph (one written field)
    may carry '가설' at most once and one uncertainty disclaimer at most once."""
    from council.validate import style_counts
    page = re.sub(r"<(script|style)\b[\s\S]*?</\1>", " ", page)
    probs = []
    starts = [(m.start(), m.group(1)) for m in re.finditer(r'<(?:section|div) id="(sec-[a-z-]+)"', page)]
    for k, (pos, sid) in enumerate(starts):
        if sid not in MAIN_IDS:
            continue
        end = next((p for p, i in starts[k + 1:] if i in MAIN_IDS or i in ("sec-appendix", "sec-agent-detail")), len(page))
        hyp, hedge = style_counts(_visible(page[pos:end]))
        if sid == "sec-asset-detail":       # one written rationale per committee member and asset
            continue
        if hyp > 1 or hedge > 1:
            probs.append(f"{name}: #{sid} has '가설' {hyp}x, uncertainty notices {hedge}x (max 1 each, RV-14)")
    units = re.findall(r"<(p|li|td)\b[^>]*>([\s\S]*?)</\1>", page)
    for _, body in units:
        hyp, hedge = style_counts(_visible(body))
        if hyp > 1 or hedge > 1:
            probs.append(f"{name}: a paragraph has '가설' {hyp}x, uncertainty notices {hedge}x (max 1 each, RV-14)")
    return probs


def shell_skeleton() -> list:
    """Header/footer skeleton of the vendored partials (kept identical to the hub's by the hash check)."""
    return shell_dom.skeleton(shell_dom.fill_partials(ui.partial("site-header.html", CUR_HOME="", CUR_PF="", CUR_INV="", CUR_APT=""),
                                                      ui.partial("site-footer.html", SOURCES="<p>x</p>",
                                                                 DISCLAIMER="<p>x</p>", GENERATED="<p>x</p>")))


def check_site(out: Path) -> list[str]:
    out = Path(out)
    probs = []
    if not (out / "index.html").exists():
        return ["index.html missing"]
    fund = (out / "data" / "fund").exists()
    if fund:
        from council.fund.page import FUND_IDS, FUND_PAGES
        from council.weekly.page import REPORT_IDS
        probs += check_page(out / "council.html", FUND_IDS)
        for p in [out / "index.html", *sorted((out / "w").glob("*.html"))] if (out / "explore.html").exists() else []:
            probs += check_page(p, REPORT_IDS)
        for n in (*FUND_PAGES, "history"):
            probs += check_page(out / f"{n}.html", ["site-header", "report-head", "site-footer", "disclaimer"])
    for d in [*([] if fund else [out]), *sorted((out / "runs").glob("*"))]:
        probs += check_page(d / "index.html", REQUIRED_IDS)
        page = (d / "index.html").read_text(encoding="utf-8")
        probs += [f"{d.name}/index.html: old anchor #{i} is gone" for links in MOVED.values() for i, _ in links if f'id="{i}"' not in page]
        if d != out:
            probs += check_page(d / "debate.html", DEBATE_IDS)
            probs += check_page(d / "record.html", RECORD_IDS) + check_page(d / "data.html", DATA_IDS)
    allowed: set[str] = set()
    for af in out.glob("data/runs/*/anchors.json"):
        allowed |= {a.get("display") or "" for a in json.loads(af.read_text(encoding="utf-8")).get("anchors", [])} - {""}
    for rf in out.glob("data/reports/*.json"):          # 보고서 표에 보이는 값(자릿수를 지표마다 고정한다)
        allowed |= {r[k] for rs in json.loads(rf.read_text(encoding="utf-8"))["rows"].values() for r in rs for k in ("now", "prev", "chg", "y1")}
    for page in sorted(out.rglob("*.html")):
        txt = page.read_text(encoding="utf-8")
        rel = str(page.relative_to(out))
        probs += number_render_problems(txt, rel, allowed) + style_render_problems(txt, rel)
        if shell_dom.skeleton(txt) != shell_skeleton():
            probs.append(f"{rel}: site header/footer structure differs from the shared research-ui partials (RV-16)")
    for agent in agent_ids():
        probs += check_page(out / "agents" / f"{agent}.html", ["site-footer", "disclaimer", "agent-score", "agent-history"])
    probs += check_page(out / "archive.html", ["site-footer", "disclaimer", "archive-list", "archive-chart"])
    probs += check_page(out / "methodology.html", ["site-footer", "disclaimer", "m-data", "m-protocol",
                                                     "m-assets", "m-validation", "m-sources", "m-glossary", "m-usage", "m-limits"])
    return probs
