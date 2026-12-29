"""Weekly run of the paper fund: mark accounts, decide when due, combine, explain, save."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any, Callable

from council import calendar as calmod
from council.config import ROOT, agent_ids, load_yaml, settings
from council.context.brief import brief_text, make_brief
from council.data.anchors import build_anchors
from council.data.earnings import add_earnings_anchors
from council.data.fred import FredError, Series, fetch_series
from council.debate import Ctx, commit_sha, get_backend, now_utc, validated_call
from council.fund import backtest, book, committee, history, members
from council.fund.history import ASSETS
from council.llm.base import AuthError
from council.personas import all_cards, card_prompt_text
from council.prompts import render
from council.schemas import FundJudgement, FundReview, PlainText
from council.store import read_json, write_json
from council.timing import TimingContext, annotate_released
from council.validate import anchor_id_problems
from council.weekly import report as weekly

log = logging.getLogger(__name__)
FUND_DIR = ROOT / "data" / "fund"
EXTRA = ("BAA10Y", "VIXCLS", "DTB3", "DGS10", "SP500")
OPS = {">": lambda a, b: a > b, "<": lambda a, b: a < b, ">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b}
NEEDED = ("ust10y", "real10y", "breakeven10y", "curve_10y2y", "ust10y_chg_4w_bp", "usd_broad_chg_4w_pct", "fwd_pe", "fwd_pe_10y_avg",
          "fwd_eps", "fwd_eps_chg_4w_pct", "core_pce_yoy", "core_cpi_mom", "unrate_chg", "payrolls_chg", "claims_4wk", "sp500")


def procedures() -> dict:
    return load_yaml(ROOT / "config" / "fund_procedures.yaml")


def list_decisions(folder: Path = FUND_DIR) -> list[str]:
    return sorted(p.stem for p in (folder / "decisions").glob("20*.json"))


def _upto(s: Series, asof: date) -> list[tuple[date, float]]:
    return [(d, v) for d, v in s.valid() if d <= asof]


def exit_hits(prev: dict | None, avals: dict[str, float]) -> list[dict]:
    return [e for e in (prev or {}).get("exits", []) if e["anchor_id"] in avals and OPS[e["op"]](avals[e["anchor_id"]], e["threshold"])]


def due(prev: dict | None, run_date: str, hits: list) -> str | None:
    if not prev:
        return "첫 결정"
    if prev["decided_on"][:7] != run_date[:7]:
        return "월간 결정"
    return "조건 충족" if hits else None


def _pct(w: dict[str, float]) -> str:
    c = members.cfg()["assets"]
    return ", ".join(f"{c[a]['label_ko']} {round(w[a] * 100)}" for a in ASSETS)


def _direction(new: dict[str, float], base: dict[str, float]) -> str:
    c = members.cfg()["assets"]
    d = {a: new[a] - base[a] for a in ASSETS}
    out = [f"- {c[a]['label_ko']}: 기본 포트폴리오보다 {'많이' if d[a] > 0 else '적게'} 담음" for a in ASSETS if abs(d[a]) >= 0.005]
    return "\n".join(out) or "- 기본 포트폴리오와 같음"


def run(run_date: str, backend_name: str, folder: Path = FUND_DIR, backend: Any = None, fetcher: Callable | None = None,
        hist_dir: Path = history.HIST_DIR, refresh_history: bool = True, earnings_kw: dict | None = None,
        db_path: Path | None = None, report: dict | None = None, views: dict | None = None) -> dict[str, Any]:
    """report, views: 같은 날의 주간 보고서와 위원 해석(council.weekly). 있으면 위원이 함께 읽고, 뉴스는 다시 찾지 않는다."""
    started, asof, c = now_utc(), date.fromisoformat(run_date), members.cfg()
    if backend is None:
        backend = get_backend(backend_name)
    hist_status = history.refresh(hist_dir) if refresh_history else {"checked_on": run_date}
    get = fetcher or fetch_series
    raw: dict[str, Series] = {}
    anchors, _ = build_anchors(asof, get, keep=raw)
    anchors, earn = add_earnings_anchors(anchors, asof, db_path or ROOT / settings()["paths"]["db_path"], **(earnings_kw or {}))
    cal = calmod.load()
    anchors = annotate_released(anchors, cal)
    extra: dict[str, list] = {}
    for k in EXTRA:
        try:
            extra[k] = _upto(get(k), asof)
        except FredError:
            if k in ("SP500", "DGS10", "DTB3"):
                raise                      # accounts cannot be valued: fail the run and keep last week's page
            extra[k] = []
    avals = {a.anchor_id: float(a.value) for a in anchors if a.value is not None}
    avals["dtb3"] = extra["DTB3"][-1][1]
    ids = agent_ids()
    ctx = Ctx(run_date=run_date, backend_name=backend_name, backend=backend, anchors=anchors, agents=ids, models=dict(settings()["models"]))
    ctx.timing = TimingContext.build(asof, anchors, cal)
    missing = [k for k in NEEDED if k not in avals] + [k for k in ("BAA10Y", "VIXCLS") if not extra[k]]
    if missing:
        ctx.warn(f"지표를 받지 못해 비중을 새로 계산하지 않음: {', '.join(missing)}")

    # ---- accounts up to date first, so decisions can see results
    months, sp = history.load(hist_dir), history.shiller(hist_dir)
    last = sp[max(ym for ym, r in sp.items() if r["div"])]
    gold = [float(r["Price"]) for r in history._rows("gold", hist_dir)][-1]
    px = book.Prices(extra["SP500"], extra["DGS10"], extra["DTB3"], gold, last["div"] / last["price"])
    accounts = ["committee", "base", "code_only", "sixty_forty", "sp500", *ids, *(f"{i}:code" for i in ids)]
    ledger = read_json(folder / "ledger.json") or book.new_ledger(accounts)
    book.mark(ledger, px, c["cost_one_way"])

    dates = [d for d in list_decisions(folder) if d < run_date]
    prev = read_json(folder / "decisions" / f"{dates[-1]}.json") if dates else None
    pm = (prev or {}).get("members", {})
    levels = {a: [1.0] for a in ASSETS}
    for m in months:
        for a in ASSETS:
            levels[a].append(levels[a][-1] * (1 + m.r(a)))
    base_w = backtest.trend_weights(levels, c["base"], c["trend"]["months"], c["trend"]["cut"])
    trend = {a: levels[a][-1] >= sum(levels[a][-10:]) / 10 for a in c["base"]}

    why = {i: due(pm.get(i), run_date, exit_hits(pm.get(i), avals)) for i in ids}
    if missing:
        why = {i: None for i in ids}
    acting = [i for i in ids if why[i]]
    monthly = ((prev or {}).get("committee") or {}).get("decided_on", "")[:7] != run_date[:7]
    deciding = bool(acting) and not missing
    status, brief = "ok", (prev or {}).get("brief") or {"status": "disabled", "events": []}
    outs: dict[str, dict] = {i: dict(pm[i]) for i in ids if i in pm}
    note = (prev or {}).get("note")
    review = None

    if deciding:
        x = members.Inputs(months, sp, history._fred("cpi", hist_dir), [v for _, v in extra["BAA10Y"]], [v for _, v in extra["VIXCLS"]], avals)
        if report is not None:
            brief = report["brief"]
        elif backend is not None:
            try:
                brief, _u = make_brief(backend, run_date, anchors, ctx.models["brief"])
            except AuthError:
                raise
            except Exception as e:  # noqa: BLE001 - news is context only
                ctx.warn(f"뉴스 정리 실패: {str(e)[:150]}")

        def judge(i: str) -> tuple[str, dict]:
            old, code = pm.get(i), members.plan(i, x, 0.0)
            j: dict | None = None
            if backend is not None:
                j = _ask_member(ctx, i, code, old, ledger, brief, c, report, ((views or {}).get("members") or {}).get(i))
            dial = j["dial"] if j else (old or {}).get("dial", 0)
            full = members.plan(i, x, dial)
            rec = {"decided_on": run_date, "why": why[i], "dial": dial, "ai": bool(j), "code_weights": code.weights, "weights": full.weights,
                   "steps": full.steps, "reason_ko": "", "against_ko": "", "exits": [], "lesson_ko": "", "evidence_anchor_ids": []}
            rec.update({k: j[k] for k in ("reason_ko", "against_ko", "exits", "lesson_ko", "evidence_anchor_ids")} if j else
                       {"exits": (old or {}).get("exits", [])})
            return i, rec
        with ThreadPoolExecutor(max_workers=int(settings()["concurrency"])) as ex:
            for i, rec in ex.map(judge, acting):
                outs[i] = rec
                book.order(ledger, i, rec["weights"], run_date)
                book.order(ledger, f"{i}:code", rec["code_weights"], run_date)
        if backend is not None and not all(outs[i]["ai"] for i in acting):
            status = "ok_with_warnings"

    com = dict((prev or {}).get("committee") or {})
    if deciding:
        auth, auth_ko = committee.authority(ledger, c)
        shares = committee.member_shares(ledger, ids, c)
        p = book.perf(ledger["accounts"]["committee"])
        w, notes = committee.combine(base_w, {i: outs[i]["weights"] for i in ids}, shares, auth, p["drawdown"] if p else 0.0, c)
        code_w, _ = committee.combine(base_w, {i: outs[i]["code_weights"] for i in ids}, shares, auth, 0.0, c)
        old_w = com.get("weights")
        w, turn = committee.cap_turnover(old_w, w, c["limits"]["max_monthly_turnover"])
        if old_w and max(abs(w[a] - old_w[a]) for a in ASSETS) >= 0.10 and backend is not None:
            review = _ask_review(ctx, _direction(w, old_w), outs, brief)
            if review and review["verdict"] == "절반만":
                w = {a: (w[a] + old_w[a]) / 2 for a in ASSETS}
                notes.append("반대 검토에 따라 이번에는 절반만 옮겼습니다.")
        final = committee.tidy(w)
        if old_w and max(abs(final[a] - old_w[a]) for a in ASSETS) < c["limits"]["min_change"] - 1e-9:
            final = old_w
            notes.append("바뀌는 폭이 작아 지난 비중을 그대로 둡니다.")
        com = {"decided_on": run_date, "weights": final, "previous": old_w, "base": base_w, "code_only": committee.tidy(code_w),
               "authority": auth, "authority_ko": auth_ko, "shares": shares, "notes": sorted(set(notes)), "trend": trend}
        for acc, t in (("committee", final), ("base", base_w), ("code_only", com["code_only"]),
                       ("sixty_forty", {"equity": 0.6, "bond": 0.4, "gold": 0.0, "cash": 0.0}),
                       ("sp500", {"equity": 1.0, "bond": 0.0, "gold": 0.0, "cash": 0.0})):
            if monthly or (acc == "committee" and final != old_w) or acc == "code_only":
                book.order(ledger, acc, t, run_date)
        note = _ask_note(ctx, final, base_w, outs, brief) if backend is not None else None
        if backend is not None and note is None:
            status = "ok_with_warnings"

    doc = {"run_date": run_date, "backend": backend_name, "status": "missing_data" if missing else status, "started_at_utc": started,
           "finished_at_utc": now_utc(), "commit_sha": commit_sha(), "decided": deciding, "marked": ledger["marked"], "committee": com,
           "report": report["run_date"] if deciding and report is not None else None,
           "members": outs, "note": note, "review": review, "brief": brief, "history_status": hist_status, "earnings_status": earn["status"],
           "events": calmod.upcoming(asof, cal), "warnings": ctx.warnings,
           "usage": ctx.usage, "validation": ctx.numbers}
    write_json(folder / "ledger.json", ledger)
    write_json(folder / "decisions" / f"{run_date}.json", doc)
    write_json(folder / "anchors" / f"{run_date}.json", {"anchors": anchors})
    return doc


# ------------------------------------------------------------------ AI calls
def _step_numbers(steps: list[dict]) -> list[dict]:
    return [{"threshold": s["value"], "anchor_id": "step"} for s in steps if isinstance(s["value"], (int, float))]


def _ask_member(ctx: Ctx, i: str, code: members.Plan, old: dict | None, ledger: dict, brief: dict, c: dict,
                report: dict | None = None, view: dict | None = None) -> dict | None:
    card, proc, mc = all_cards()[i], procedures()[i], c["members"][i]
    acc, base = book.perf(ledger["accounts"][i]), book.perf(ledger["accounts"]["base"])
    if acc and base:
        gap = acc["ret"] - base["ret"]
        account = f"{acc['since']}부터 기본 포트폴리오보다 {'앞서' if gap > 0 else '뒤처져' if gap < 0 else '같게 가'}고 있다."
    else:
        account = "아직 기록이 없다."
    previous = "없음" if not old else (f"{old['decided_on']} dial {old['dial']}. 이유: {old['reason_ko']} 반대 근거: {old['against_ko']}\n"
                                      "다시 판단하기로 한 조건: " + "; ".join(e["meaning_ko"] for e in old["exits"]))
    vals = {a.anchor_id: a.value for a in ctx.anchors if a.value is not None}

    def sem(p: FundJudgement) -> list[str]:
        return anchor_id_problems(p, set(ctx.anchor_ids)) + [
            f"exits: {e.anchor_id} {e.op} {e.threshold} 는 지금 이미 충족돼 있다" for e in p.exits
            if e.anchor_id in vals and OPS[e.op](vals[e.anchor_id], e.threshold)]
    parsed, _ = validated_call(
        ctx, "fund_member", i, render("fund_member_system", card=card, card_text=card_prompt_text(card), procedure=proc["text"],
                                      dial_ko=mc["dial_ko"], plus_ko=mc["plus_ko"]),
        render("fund_member", run_date=ctx.run_date, steps=code.steps, anchors_table=ctx.table, brief_text=brief_text(brief),
               account_text=account, previous_text=previous, report_text=weekly.report_text(report) if report else "",
               view_text=f"{view['tone']}: {view['read_ko']} {view['focus_ko']} 틀릴 수 있는 점: {view['worry_ko']}" if view else ""),
        FundJudgement, ctx.models["agent"], meta={"card": card, "anchors": ctx.anchors}, semantic=sem,
        extra_thresholds=_step_numbers(code.steps) + (weekly.thresholds(report) if report else []), enums={"anchor_id": ctx.anchor_ids, "evidence_anchor_ids": ctx.anchor_ids})
    return parsed.model_dump() if parsed else None


def _reasons(outs: dict[str, dict]) -> str:
    cards = all_cards()
    order = sorted(outs, key=lambda i: -outs[i]["weights"]["equity"])
    return "\n".join(f"[{cards[i]['label_ko']}] (주식을 많이 담은 순서 {n}) " +
                     ", ".join(f"{s['label']} {s['value']}{s['unit']}" for s in outs[i]["steps"]) + f" | 판단: {outs[i]['reason_ko'] or '코드 계산만'}"
                     for n, i in enumerate(order, 1))


def _all_steps(outs: dict[str, dict]) -> list[dict]:
    return [n for o in outs.values() for n in _step_numbers(o["steps"])]


def _ask_review(ctx: Ctx, change: str, outs: dict, brief: dict) -> dict | None:
    p, _ = validated_call(ctx, "fund_review", "", render("cio_system"), render("fund_review", run_date=ctx.run_date, change_text=change,
                          reasons_text=_reasons(outs), anchors_table=ctx.table, brief_text=brief_text(brief)), FundReview, ctx.models["cio"],
                          meta={"anchors": ctx.anchors}, semantic=lambda q: anchor_id_problems(q, set(ctx.anchor_ids)),
                          extra_thresholds=_all_steps(outs), enums={"evidence_anchor_ids": ctx.anchor_ids})
    return p.model_dump() if p else None


def _ask_note(ctx: Ctx, w: dict, base_w: dict, outs: dict, brief: dict) -> dict | None:
    user = render("fund_note", run_date=ctx.run_date, change_text=_direction(w, base_w), reasons_text=_reasons(outs), anchors_table=ctx.table,
                  brief_text=brief_text(brief))
    for model in dict.fromkeys((ctx.models["cio"], ctx.models["fallback"])):
        p, _ = validated_call(ctx, "fund_note", "", "너는 투자 초보자에게 모의 포트폴리오의 결정을 쉽게 설명하는 편집자다. 투자 권유를 하지 않는다. "
                              "지정된 JSON 하나만 출력한다.", user, PlainText, model, meta={"anchors": ctx.anchors}, extra_thresholds=_all_steps(outs))
        if p:
            return p.model_dump()
    return None
