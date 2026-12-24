"""2-7 이후 변동, 2-8 큰 움직임의 이유, 2-9 달러 변화율."""
import json

import pytest

from council.config import ROOT
from council.context import moves as mv
from council.context.brief import brief_text
from council.data.anchors import anchors_table_text
from council.llm.mock import MockBackend
from council.schemas import Anchor, R1Output, R2Output
from tests.e2e.test_pipeline import run

RUN = ROOT / "data/runs/2026-12-24"


def saved(name):
    return json.loads((RUN / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def dec24():
    return saved("brief.json"), [Anchor.model_validate(a) for a in saved("anchors.json")["anchors"]]


# ── 이후 변동 ──
def test_dec24_wti_drop_is_flagged_on_every_wti_anchor(dec24):
    brief, anchors = dec24
    found = mv.later_moves(brief, anchors)
    assert [(m["series_key"], m["event_date"], m["direction"]) for m in found] == [("wti", "2026-12-23", "하락")]
    out = {a.anchor_id: a for a in mv.annotate_later(anchors, found)}
    assert all("이후 변동 있음" in out[k].later_ko for k in ("wti", "wti_chg_1w_pct", "wti_chg_4w_pct"))
    assert out["sp500"].later_ko == ""            # S&P 500은 12/23 관측이라 뒤의 뉴스가 아니다
    line = next(x for x in anchors_table_text(list(out.values())).splitlines() if x.startswith("wti_chg_1w_pct"))
    assert "⚠ 이후 변동 있음" in line and "81.29" not in line      # 보도 속 숫자는 근거가 되지 않는다


@pytest.mark.parametrize("text,key,want", [
    ("유가 3%대 급락", "wti", "하락"),
    ("WTI는 0.8% 내렸다", "wti", None),
    ("브렌트유는 그 주에 약 5.5% 올랐다", "wti", "상승"),
    ("휘발유 가격 급락으로 CPI가 내렸다", "wti", None),
    ("유가 급락에 나스닥 급등", "nasdaq", "상승"),
    ("유가 급락에 나스닥 급등", "wti", "하락"),
    ("엔비디아는 4.36% 올랐고 S&P500도 0.82% 상승했다", "sp500", None),
    ("10년물 금리는 5.02%를 넘었습니다", "ust10y", None),
])
def test_big_move_detection(text, key, want):
    assert mv.big_move_in(text, next(t for t in mv.moves_cfg()["topics"] if t["series_key"] == key)) == want


def test_using_flagged_anchor_requires_mention(dec24):
    brief, anchors = dec24
    anchors = mv.annotate_later(anchors, mv.later_moves(brief, anchors))
    r2 = lambda s: R2Output.model_validate({"rebuttals": [{"target_agent": "marks", "target_claim_id": "c1", "argument_ko": s,  # noqa: E731
                                                           "evidence_anchor_ids": ["wti_chg_1w_pct"]}], "concessions_ko": []})
    bad = r2("WTI 유가가 1주 +11.5% 올라 물가를 자극한다.")
    assert len(mv.later_problems(bad, anchors)) == 1
    assert mv.later_problems(r2("WTI 유가가 1주 +11.5% 올랐지만, 관측일 이후 크게 내렸다는 보도가 있다."), anchors) == []
    fixed, added = mv.add_later_sentences(bad, anchors)
    assert len(added) == 1 and "2026-12-23에 유가의 큰 폭 하락이 보도됐다" in fixed.rebuttals[0].argument_ko
    assert mv.later_problems(fixed, anchors) == []


def test_published_dec24_outputs_would_have_been_caught(dec24):
    brief, anchors = dec24
    anchors = mv.annotate_later(anchors, mv.later_moves(brief, anchors))
    outs = saved("r1.json")["outputs"]
    assert any(mv.later_problems(R1Output.model_validate(o), anchors) for o in outs.values())


class NewsBackend(MockBackend):
    """마지막 관측일 뒤에 유가 급락을 전하는 뉴스가 있는 회차."""
    def _brief(self, meta):
        d = super()._brief(meta)
        d["events"][0] = {**d["events"][0], "date": meta["run_date"], "title_ko": "유가 급락", "summary_ko": "WTI가 급락했다."}
        return d

    def _r1(self, meta):
        d = super()._r1(meta)
        d["evidence"][0] = {"anchor_id": "wti", "interpretation_ko": "유가 수준은 물가 압력의 신호다."}
        return d


def test_flag_reaches_every_round_and_missing_mention_is_filled(tmp_path):
    seen = []

    class B(NewsBackend):
        def raw_call(self, system, user, json_schema, model, tools, meta):
            seen.append((meta["stage"], "⚠ 이후 변동 있음" in user))
            return super().raw_call(system, user, json_schema, model, tools, meta)
    meta, store = run(tmp_path, B())
    assert {s for s, f in seen if f} >= {"r1", "r2", "r3", "cio"} and all(f for s, f in seen if s in ("r1", "r2", "r3", "cio"))
    r1 = store.load(meta["run_date"], "r1.json")["outputs"]
    assert all("보도됐다" in o["evidence"][0]["interpretation_ko"] for o in r1.values())
    assert any(r["token"] == "이후 변동 언급 없음" for r in meta["replacements"])
    saved_anchors = {a["anchor_id"]: a for a in store.load(meta["run_date"], "anchors.json")["anchors"]}
    assert saved_anchors["wti"]["later_ko"]


# ── 큰 움직임의 이유 ──
def test_dec24_big_moves(dec24):
    assert [m["id"] for m in mv.big_moves(dec24[1])] == ["equity", "ust10y", "vix", "wti"]


class ReasonBackend(MockBackend):
    def __init__(self, reasons, **k):
        super().__init__(**k)
        self.reasons = reasons

    def _brief_moves(self, meta):
        return {"reasons": self.reasons}


def _r(mid, **k):
    return {"move_id": mid, "found": True, "reason_ko": "이유", "date": "2026-12-22", "source_url": "https://example.com/a", "source_name": "매체", **k}


def test_reason_without_valid_source_becomes_unknown(dec24):
    b = ReasonBackend([_r("equity"), _r("ust10y", source_url=""), _r("vix", date="2026-11-02"), _r("wti", found=False)])
    out, usage = mv.explain_moves(b, "2026-12-24", dec24[1], "sonnet", ["WebSearch"])
    assert usage is not None and [m["found"] for m in out] == [True, False, False, False]
    assert all(m["reason_ko"] == mv.UNKNOWN_KO for m in out[1:])
    text = brief_text({"events": [], "moves": out})
    assert mv.UNKNOWN_KO in text and "이유를 지어내지 마라" in text


def test_reason_search_failure_never_stops(dec24):
    out, usage = mv.explain_moves(MockBackend(fail_plan={("brief_moves", "*"): "schema"}), "2026-12-24", dec24[1], "sonnet", [])
    assert usage is None and out and not any(m["found"] for m in out)


def test_no_big_move_no_call(dec24):
    calm = [a.model_copy(update={"value": 0.1}) for a in dec24[1] if a.value is not None]
    b = MockBackend()
    assert mv.explain_moves(b, "2026-12-24", calm, "sonnet", []) == ([], None) and b.calls == []


# ── 달러 ──
def test_dollar_change_anchors(amap):
    for tag in ("1w", "4w"):
        a = amap[f"usd_broad_chg_{tag}_pct"]
        assert a.value is not None and a.unit == "%" and a.display[0] in "+−" and a.derived
