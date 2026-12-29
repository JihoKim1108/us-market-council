"""Numeric cross-check against the anchor table and quote-rule enforcement (REQ-03, REQ-04).

Every number in LLM narrative fields must be (a) an anchor value (rounding allowed at
display precision), (b) a value the code derived mechanically (abs, unit conversion,
numbers in code-written anchor notes), (c) whitelisted (years, dates, scores -5..+5,
horizons, ordinals, policy constants) or (d) a threshold the same run declared in a
machine-readable falsifier/watch item.
"""
from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from council.config import settings
from council.schemas import Anchor

UNVERIFIED_MARK = "⚠ 미검증 수치"

# ------------------------------------------------------------------ preprocessing
_REMOVE_PATTERNS = [
    r"\d{4}[-./]\d{1,2}[-./]\d{1,2}",                  # dates 2026-11-25
    r"\d{4}[-./]\d{1,2}(?![\d.])",                      # 2026-10
    r"\d{4}\s*년\s*\d{1,2}\s*월(\s*\d{1,2}\s*일)?",      # 2026년 10월 3일
    r"\d{1,2}\s*월\s*\d{1,2}\s*일",                     # 11월 25일
    r"\d{4}\s*년\s*[1-4]\s*분기",                        # 2026년 3분기
    r"\b[Qq][1-4]\s*\d{4}\b", r"\b\d{4}\s*[Qq][1-4]\b",    # Q4 2026, 2026Q4 (quarter labels)
    r"\d{1,2}/\d{1,2}(?!\d)",                           # 11/25
    r"S&P\s*500", r"나스닥\s*100", r"Nasdaq\s*100", r"Russell\s*2000", r"러셀\s*2000",
    r"(Mag|Magnificent|매그니피센트|M)\s*7", r"G\s?(7|20)", r"COVID-19", r"코로나\s*19",
    r"\b[RQH][1-4]\b", r"\d+s\d+s", r"[A-Za-z]+\d+[A-Za-z\d_]*",   # identifiers like ust10y, 2s10s
    r"\d+\s*[~\-–]\s*\d+\s*(주|개월|년|분기|일)",          # horizon ranges 1~4주, 3~12개월
    r"7\s*[×x]\s*7",
]
_REMOVE_RE = re.compile("|".join(f"(?:{p})" for p in _REMOVE_PATTERNS))

NUM_RE = re.compile(r"(?<![A-Za-z0-9_.,])([+\-−–]?)(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?(?![\d])")

MULT = {"조": 1e12, "억": 1e8, "만": 1e4, "천": 1e3, "k": 1e3, "K": 1e3}

UNIT_RE = re.compile(r"^\s*(%p|%포인트|%|bp|bps|pp|포인트|pt|달러|\$|배럴|건|명|천|만|억|조|k|K|년물|년|개월|주|월|일|분기|"
                     r"위|번째|차|인|개|점|회|배|선|대)")


@dataclass
class NumToken:
    raw: str
    value: float          # signed literal value (before multiplier)
    decimals: int
    unit: str
    mult: float
    start: int
    end: int

    @property
    def scaled(self) -> float:
        return self.value * self.mult

    @property
    def step(self) -> float:
        return (10 ** -self.decimals) * self.mult


def _clean(text: str) -> str:
    text = text.replace("−", "-").replace("–", "-")
    return _REMOVE_RE.sub(lambda m: " " * len(m.group(0)), text)


def extract_numbers(text: str) -> list[NumToken]:
    clean = _clean(text)
    out: list[NumToken] = []
    for m in NUM_RE.finditer(clean):
        sign, intpart, frac = m.group(1), m.group(2), m.group(3)
        val = float(intpart.replace(",", "") + ("." + frac if frac else ""))
        if sign in ("-",):
            val = -val
        # a hyphen glued between two words ("1-4") is not a sign
        if sign and m.start() > 0 and clean[m.start() - 1].isalnum():
            val = abs(val)
        rest = clean[m.end():m.end() + 6]
        um = UNIT_RE.match(rest)
        unit = um.group(1) if um else ""
        mult = 1.0
        if unit in MULT:
            mult = MULT[unit]
            rest2 = rest[um.end():]
            um2 = UNIT_RE.match(rest2)
            unit = (unit + (um2.group(1) if um2 else ""))
        out.append(NumToken(raw=m.group(0).strip(), value=val, decimals=len(frac or ""), unit=unit, mult=mult,
                            start=m.start(), end=m.end()))
    return out


# ------------------------------------------------------------------ allowed values
@dataclass
class Allowed:
    value: float
    decimals: int
    source: str
    kind: str = "any"     # pct | bp | count | level | any


def token_kind(tok: "NumToken") -> str:
    u = tok.unit
    if u.startswith(("%", "pp")) or u == "%포인트":
        return "pct"
    if u in ("bp", "bps"):
        return "bp"
    if tok.mult != 1.0 or u in ("명", "건"):
        return "count"
    return "any"


def kinds_compatible(tok_kind: str, cand_kind: str) -> bool:
    return tok_kind == "any" or cand_kind == "any" or tok_kind == cand_kind


def anchor_candidates(anchors: Iterable[Anchor]) -> list[Allowed]:
    out: list[Allowed] = []
    for a in anchors:
        if a.value is None:
            continue
        v, d = float(a.value), a.decimals
        base_kind = {"%": "pct", "%p": "pct", "bp": "bp", "건": "count", "천 명": "count"}.get(a.unit, "level")
        vals = {(v, base_kind), (abs(v), base_kind)}
        if a.unit == "천 명":
            vals |= {(v * 1000, "count"), (abs(v) * 1000, "count"), (v, "any"), (abs(v), "any"), (v, "kilo")}
        if a.unit == "bp":
            vals |= {(v / 100, "pct"), (abs(v) / 100, "pct")}
        if a.unit in ("%", "%p"):
            vals |= {(v * 100, "bp"), (abs(v) * 100, "bp")}
        for x, k in vals:
            out.append(Allowed(x, d, a.anchor_id, "any" if k == "level" else k))
        for tok in extract_numbers(a.note_ko or ""):
            out.append(Allowed(abs(tok.scaled), tok.decimals, f"{a.anchor_id}:note"))
    return out


def threshold_candidates(items: Iterable[dict | BaseModel]) -> list[Allowed]:
    out: list[Allowed] = []
    for it in items:
        d = it.model_dump() if isinstance(it, BaseModel) else it
        t = d.get("threshold")
        if t is None:
            continue
        t = float(t)
        decs = max(0, len(repr(t).split(".")[1].rstrip("0"))) if "." in repr(t) else 0
        for x in {t, abs(t), t * 100, abs(t) * 100, t / 100}:
            out.append(Allowed(x, decs, f"threshold:{d.get('anchor_id', '')}"))
    return out


def _matches(tok: NumToken, cand: Allowed) -> bool:
    if cand.kind == "kilo":
        # an anchor kept in thousands (e.g. payrolls "−6천 명") quoted with the same "천" unit:
        # compare the literal digits at the anchor's own precision
        if tok.mult != 1000.0:
            return False
        return (abs(abs(tok.value) - abs(cand.value)) <= (10 ** -tok.decimals) / 2 + 1e-9
                and tok.decimals <= max(cand.decimals, 0) + 1)
    if not kinds_compatible(token_kind(tok), cand.kind):
        return False
    x = abs(tok.scaled)
    c = abs(cand.value)
    tol = tok.step / 2 + 1e-9 * max(1.0, c)
    if abs(x - c) > tol:
        return False
    if tok.mult != 1.0 and abs(x - c) <= 1e-6 * max(1.0, c):
        return True                    # "4.7만 명"처럼 표시값을 그대로 옮긴 경우
    # precision may not be coarser than one decimal below display precision (or 0.1% relative)
    max_step = max(10 ** -(cand.decimals - 1) if cand.decimals >= 1 else 1.0, 0.001 * c)
    if tok.mult != 1.0:
        max_step = max(max_step, 0.02 * c)
    return tok.step <= max_step + 1e-12


def _whitelisted(tok: NumToken, constants: list[dict]) -> bool:
    v = abs(tok.value)
    is_int = tok.decimals == 0
    u = tok.unit
    if tok.mult != 1.0:
        return False
    if is_int and 1900 <= v <= 2100 and u in ("", "년", "년대"):
        return True
    if is_int and u in ("년물",) and v <= 30:
        return True
    if is_int and u == "년" and v <= 30:
        return True
    if is_int and u == "월" and 1 <= v <= 12:
        return True
    if is_int and u == "일" and 1 <= v <= 31:
        return True
    if is_int and u == "분기" and 1 <= v <= 4:
        return True
    if is_int and u == "주" and 1 <= v <= 52:
        return True
    if is_int and u == "개월" and 1 <= v <= 36:
        return True
    if is_int and u in ("위", "번째", "차", "인", "개", "명", "회") and v <= 10:
        return True
    if is_int and u in ("", "점") and -5 <= tok.value <= 5:
        return True
    for c in constants:
        if math.isclose(v, float(c["value"])) and (u.startswith(c["unit"]) or (c["unit"] == "bp" and u == "bps")):
            return True
    return False


@dataclass
class Violation:
    path: str
    token: str
    sentence: str


@dataclass
class NumberReport:
    violations: list[Violation] = field(default_factory=list)
    checked_tokens: int = 0

    @property
    def ok(self) -> bool:
        return not self.violations


def iter_text_fields(obj: Any, path: str = "") -> Iterable[tuple[str, str]]:
    """Yield (path, text) for every narrative string field (names ending in _ko)."""
    if isinstance(obj, BaseModel):
        obj = obj.model_dump()
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}" if path else k
            if isinstance(v, str) and k.endswith("_ko"):
                yield p, v
            elif isinstance(v, list) and k.endswith("_ko"):
                for i, s in enumerate(v):
                    if isinstance(s, str):
                        yield f"{p}[{i}]", s
            else:
                yield from iter_text_fields(v, p)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from iter_text_fields(v, f"{path}[{i}]")


def sentence_of(text: str, pos: int) -> str:
    starts = [m.end() for m in re.finditer(r"[.!?。]\s+|\n", text[:pos])]
    s = starts[-1] if starts else 0
    m = re.search(r"[.!?。](\s|$)|\n", text[pos:])
    e = pos + m.end() if m else len(text)
    return text[s:e].strip()


class NumberValidator:
    def __init__(self, anchors: list[Anchor], extra: list[Allowed] | None = None):
        self.anchors = anchors
        self.allowed = anchor_candidates(anchors) + list(extra or [])
        self.constants = settings()["validator"]["constants"]

    def with_thresholds(self, items: Iterable[dict | BaseModel]) -> "NumberValidator":
        nv = NumberValidator(self.anchors, self.allowed[:])
        nv.allowed += threshold_candidates(items)
        nv.allowed = nv.allowed
        return nv

    def token_ok(self, tok: NumToken) -> bool:
        if _whitelisted(tok, self.constants):
            return True
        return any(_matches(tok, c) for c in self.allowed)

    def check_text(self, text: str, path: str = "") -> NumberReport:
        rep = NumberReport()
        for tok in extract_numbers(text):
            rep.checked_tokens += 1
            if not self.token_ok(tok):
                rep.violations.append(Violation(path, tok.raw, sentence_of(text, tok.start)))
        return rep

    def check(self, obj: Any) -> NumberReport:
        rep = NumberReport()
        for p, t in iter_text_fields(obj):
            r = self.check_text(t, p)
            rep.checked_tokens += r.checked_tokens
            rep.violations += r.violations
        return rep


def _path_parts(path: str) -> list[str]:
    return re.findall(r"[^.\[\]]+|\[\d+\]", path)


def _anchor_ids_in(node: Any) -> list[str]:
    """Anchor ids a container object points at (closest evidence for a sentence)."""
    out: list[str] = []
    if not isinstance(node, dict):
        return out
    for aid in node.get("evidence_anchor_ids", []) or []:
        out.append(aid)
    if isinstance(node.get("anchor_id"), str):
        out.append(node["anchor_id"])
    for ev in node.get("evidence", []) or []:
        if isinstance(ev, dict) and isinstance(ev.get("anchor_id"), str):
            out.append(ev["anchor_id"])
    for k in ("falsifier", "trigger"):
        if isinstance(node.get(k), dict) and isinstance(node[k].get("anchor_id"), str):
            out.append(node[k]["anchor_id"])
    return out


def fallback_sentence(anchor_ids: list[str], amap: dict[str, Anchor]) -> str:
    """Deterministic replacement built only from anchor values (RV-04)."""
    parts = []
    for aid in dict.fromkeys(anchor_ids):
        a = amap.get(aid)
        if a is None or a.value is None:
            continue
        parts.append(f"{a.label_ko} {a.display}(관측일 {a.obs_date})")
        if len(parts) == 2:
            break
    if not parts:
        return "이 판단의 수치 근거는 위 앵커 표를 따른다."
    return "근거 지표 최신 값: " + ", ".join(parts) + "."


def replace_unverified(obj: BaseModel, violations: list[Violation], anchors: list[Anchor]) -> tuple[BaseModel, list[dict]]:
    """Replace each sentence that still fails the numeric cross-check with a deterministic
    sentence built from anchors. Returns the new object and an internal log (never rendered)."""
    data = obj.model_dump()
    amap = {a.anchor_id: a for a in anchors}
    top_ids = _anchor_ids_in(data)
    for k in ("falsifiers", "watchlist", "asset_calls", "asset_views"):
        for it in data.get(k, []) or []:
            top_ids += _anchor_ids_in(it)
    log: list[dict] = []
    for v in violations:
        parts = _path_parts(v.path)
        cur: Any = data
        near: list[str] = []
        for p in parts[:-1]:
            cur = cur[int(p[1:-1])] if p.startswith("[") else cur[p]
            near = _anchor_ids_in(cur) + near
        last = parts[-1]
        key: Any = int(last[1:-1]) if last.startswith("[") else last
        text = cur[key]
        if not isinstance(text, str) or not v.sentence or v.sentence not in text:
            continue
        repl = fallback_sentence(near + top_ids, amap)
        cur[key] = text.replace(v.sentence, repl, 1)
        log.append({"path": v.path, "token": v.token, "replacement": repl})
    return type(obj).model_validate(data), log


LEGACY_MARK_RE = re.compile(r"\[" + re.escape(UNVERIFIED_MARK) + r"\]\s*([^\n]*?[.!?。])(?=\s|$)")


def scrub_legacy_marks(text: str, anchor_ids: list[str], amap: dict[str, Anchor]) -> str:
    """Runs stored before RV-04 may carry '[⚠ 미검증 수치] sentence'. Replace the marked
    sentence with the same deterministic fallback so it never reaches a public page."""
    if UNVERIFIED_MARK not in text:
        return text
    text = LEGACY_MARK_RE.sub(lambda m: fallback_sentence(anchor_ids, amap), text)
    return text.replace(f"[{UNVERIFIED_MARK}]", "").replace(UNVERIFIED_MARK, "")


# ------------------------------------------------------------------ quotes
QUOTE_RE = re.compile(r"[\"“”]([^\"“”]{1,300})[\"“”]")


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def enforce_quotes(obj: BaseModel, registered: list[str]) -> tuple[BaseModel, list[str]]:
    """Remove quotation marks around text that is not a registered verbatim quote."""
    reg = [_norm(q) for q in registered]
    data = obj.model_dump()
    removed: list[str] = []

    def fix(text: str) -> str:
        def repl(m: re.Match) -> str:
            inner = m.group(1)
            if any(_norm(inner) == r or (len(_norm(inner)) > 3 and _norm(inner) in r) for r in reg):
                return m.group(0)
            removed.append(inner)
            return inner
        return QUOTE_RE.sub(repl, text)

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: (fix(v) if isinstance(v, str) and k.endswith("_ko") else
                        [fix(x) if isinstance(x, str) else walk(x) for x in v] if isinstance(v, list) and k.endswith("_ko")
                        else walk(v)) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return type(obj).model_validate(walk(data)), removed


# ------------------------------------------------------------------ semantic checks
def anchor_id_problems(obj: BaseModel, valid: set[str]) -> list[str]:
    d = obj.model_dump()
    probs: list[str] = []
    for key in ("evidence", "falsifiers", "watchlist"):
        for i, it in enumerate(d.get(key, []) or []):
            if it.get("anchor_id") not in valid:
                probs.append(f"{key}[{i}].anchor_id '{it.get('anchor_id')}' 는 앵커 표에 없음")
    for i, rb in enumerate(d.get("rebuttals", []) or []):
        for aid in rb.get("evidence_anchor_ids", []):
            if aid not in valid:
                probs.append(f"rebuttals[{i}].evidence_anchor_ids '{aid}' 는 앵커 표에 없음")
    return probs


def consensus_problems(item: dict, r3: dict[str, dict], min_support: int = 4) -> list[str]:
    """A consensus item needs >= min_support known agents, and every supporter must
    (a) list at least one co-supporter in its R3 `agrees_with` (positive alignment) and
    (b) not list a majority of the co-supporters in its R3 `disagrees_with`.
    (R3 relations describe overall stance, so a single overall disagreement does not
    by itself contradict agreement on one specific point; see docs/DECISIONS.md D-012.)"""
    sup = list(dict.fromkeys(item.get("supporting_agents", [])))
    probs: list[str] = []
    unknown = [a for a in sup if a not in r3]
    if unknown:
        probs.append(f"알 수 없는 에이전트: {unknown}")
    sup = [a for a in sup if a in r3]
    if len(sup) < min_support:
        probs.append(f"지지 에이전트 {len(sup)}명 (최소 {min_support}명 필요)")
        return probs
    for a in sup:
        others = set(sup) - {a}
        agr = {x["agent"] for x in r3[a].get("agrees_with", [])} & others
        dis = {x["agent"] for x in r3[a].get("disagrees_with", [])} & others
        if not agr:
            probs.append(f"{a} 는 R3에서 다른 지지자 누구와도 공감을 표명하지 않음")
        if len(dis) * 2 > len(others):
            probs.append(f"{a} 는 R3에서 다른 지지자 과반 {sorted(dis)} 와 불일치를 표명")
    return probs


def conflict_problems(item: dict, agents: set[str]) -> list[str]:
    a, b = set(item.get("side_a_agents", [])), set(item.get("side_b_agents", []))
    probs = []
    if a & b:
        probs.append(f"양쪽에 동시에 속한 에이전트: {sorted(a & b)}")
    if (a | b) - agents:
        probs.append(f"알 수 없는 에이전트: {sorted((a | b) - agents)}")
    return probs


def response_problems(responses: list[dict], received: list[tuple[str, str]]) -> list[str]:
    """R3 must answer every received rebuttal exactly once and nothing else."""
    want = list(dict.fromkeys(received))
    got = [(r["from_agent"], r["claim_id"]) for r in responses]
    probs = []
    for k in want:
        n = got.count(k)
        if n == 0:
            probs.append(f"responses: {k[0]} 의 {k[1]} 반박에 대한 수용 여부 누락")
        elif n > 1:
            probs.append(f"responses: {k[0]} 의 {k[1]} 반박에 응답이 {n}개(1개여야 함)")
    for k in dict.fromkeys(got):
        if k not in want:
            probs.append(f"responses: 받지 않은 반박 {k[0]}/{k[1]} 에 응답함")
    return probs


# ------------------------------------------------------------------ asset views
def asset_view_problems(views: list[dict], valid_anchor_ids: set[str]) -> list[str]:
    """Exactly one view per (asset, horizon); a non-abstaining view needs evidence and a falsifier."""
    from council.config import asset_ids
    probs: list[str] = []
    seen: dict[tuple[str, str], int] = {}
    for v in views:
        k = (v["asset"], v["horizon"])
        seen[k] = seen.get(k, 0) + 1
        tag = f"asset_views[{v['asset']}/{v['horizon']}]"
        if v["view"] == "기권":
            continue
        if not v.get("evidence_anchor_ids"):
            probs.append(f"{tag}: 기권이 아니면 근거 앵커가 1개 이상 필요")
        for aid in v.get("evidence_anchor_ids", []):
            if aid not in valid_anchor_ids:
                probs.append(f"{tag}: 근거 앵커 '{aid}' 가 앵커 표에 없음")
        f = v.get("falsifier")
        if not f:
            probs.append(f"{tag}: 기권이 아니면 반증 조건이 필요")
        elif f["anchor_id"] not in valid_anchor_ids:
            probs.append(f"{tag}: 반증 조건 앵커 '{f['anchor_id']}' 가 앵커 표에 없음")
    for a in asset_ids():
        for h in ("short", "mid"):
            n = seen.get((a, h), 0)
            if n != 1:
                probs.append(f"asset_views: {a}/{h} 시각이 {n}개(정확히 1개여야 함)")
    return probs


def asset_call_problems(calls: list[dict], distribution: dict, valid_anchor_ids: set[str]) -> list[str]:
    """CIO asset calls: one per (asset, horizon); a call that differs from the agents' plurality
    must say why; the trigger must point at a real anchor and propose a different view."""
    from council.config import asset_ids
    probs: list[str] = []
    seen: dict[tuple[str, str], int] = {}
    for c in calls:
        k = (c["asset"], c["horizon"])
        seen[k] = seen.get(k, 0) + 1
        tag = f"asset_calls[{c['asset']}/{c['horizon']}]"
        plural = ((distribution.get(c["asset"]) or {}).get(c["horizon"]) or {}).get("plurality")
        if plural and c["view"] != plural and not c.get("majority_note_ko", "").strip():
            probs.append(f"{tag}: 위원 다수 시각({plural})과 다르므로 majority_note_ko에 이유가 필요")
        t = c["trigger"]
        if t["anchor_id"] not in valid_anchor_ids:
            probs.append(f"{tag}: trigger 앵커 '{t['anchor_id']}' 가 앵커 표에 없음")
        if t["new_view"] == c["view"]:
            probs.append(f"{tag}: trigger 의 new_view 가 현재 시각과 같음")
    for a in asset_ids():
        for h in ("short", "mid"):
            if seen.get((a, h), 0) != 1:
                probs.append(f"asset_calls: {a}/{h} 판단이 {seen.get((a, h), 0)}개(정확히 1개여야 함)")
    return probs


# ------------------------------------------------------------------ guardrails
_GUARD_PATTERNS = [
    (re.compile(r"(매수|매도|사|팔)(하)?(라|세요|십시오)(?![가-힣])"), "매수·매도 지시"),
    (re.compile(r"지금\s*(당장\s*)?(사야|팔아야|매수|매도)"), "타이밍 지시"),
    (re.compile(r"레버리지[를을]?\s*(써|사용|활용|늘려)"), "레버리지 권유"),
    (re.compile(r"(수익|원금)\s*(을|이)?\s*(보장|확실)"), "수익 보장 표현"),
    (re.compile(r"(?<![A-Za-z])ETFs?(?![A-Za-z])|상장지수펀드|티커"), "상품·티커 언급"),
    (re.compile(r"비중을?\s*\d+(\.\d+)?\s*%"), "구체적 비중(%) 제시"),
    (re.compile(r"(저는|나는|제가|내가)\s*(에드\s*)?(야데니|손더스|모부신|엘\s*에리언|막스|달리오|그랜섬)"), "본인 사칭"),
]


def guardrail_problems(obj: Any) -> list[str]:
    """Judgment-aid limits: no buy/sell orders, timing, leverage, guaranteed returns,
    products/tickers, explicit weights, or speaking as the real person."""
    probs = []
    for path, text in iter_text_fields(obj):
        for rx, label in _GUARD_PATTERNS:
            m = rx.search(text)
            if m:
                probs.append(f"{path}: 금지 표현({label}) '{m.group(0)}' — 판단 보조 범위를 넘음")
    return probs


# ---------------------------------------------------------------- RV-09: "no data" claims about data that exists
MISSING_RE = re.compile(r"(앵커\s*표?에\s*(?:는\s*)?없|앵커에\s*없|데이터가\s*없|자료가\s*없|확인할\s*수\s*없|제공되지\s*않)")
MISSING_TOPICS = [
    (re.compile(r"EPS|주당순이익|이익\s*추정|이익\s*수정|실적\s*추정"), ("fwd_eps", "fwd_eps_chg_4w_pct", "eps_growth_q")),
    (re.compile(r"P/?E|PER|주가수익비율|밸류에이션\s*배수|이익\s*배수"), ("fwd_pe",)),
    (re.compile(r"위험\s*프리미엄|ERP|이익수익률"), ("erp_proxy",)),
    (re.compile(r"가이던스"), ("guidance_neg", "guidance_pos")),
    (re.compile(r"서프라이즈|예상\s*상회"), ("eps_surprise_pos_pct",)),
]


def missing_data_violations(obj: Any, anchors: list[Anchor]) -> list[Violation]:
    """Sentences saying a figure is unavailable while the anchor table has it (regenerate → replace)."""
    have = {a.anchor_id for a in anchors if a.value is not None}
    out: list[Violation] = []
    for path, text in iter_text_fields(obj):
        for m in re.finditer(r"(?:[^.!?。\n]|(?<=\d)\.(?=\d))+[.!?。]?", text):
            s = m.group(0).strip()
            if not MISSING_RE.search(s):
                continue
            for topic, ids in MISSING_TOPICS:
                if topic.search(s) and any(i in have for i in ids):
                    out.append(Violation(path, f"데이터 있음({'/'.join(i for i in ids if i in have)})", s))
                    break
    return out


# ---------------------------------------------------------------- RV-14: style limits per section
HEDGE_RE = re.compile(r"불확실|단정하기\s*어렵|단정할\s*수\s*없|확실하지\s*않|판단하기\s*어렵|예단하기\s*어렵|알\s*수\s*없")


def style_counts(text: str) -> tuple[int, int]:
    return len(re.findall("가설", text)), len(HEDGE_RE.findall(text))


def style_problems(obj: Any) -> list[str]:
    """Each narrative field is one section: '가설' ≤ 1 and uncertainty disclaimers ≤ 1."""
    probs = []
    for path, text in iter_text_fields(obj):
        hyp, hedge = style_counts(text)
        if hyp > 1:
            probs.append(f"{path}: '가설'을 {hyp}회 썼다(섹션당 최대 1회) — 단정형으로 쓰고 반증 조건으로 한정하라")
        if hedge > 1:
            probs.append(f"{path}: 불확실성 고지를 {hedge}회 썼다(섹션당 1회) — 주장은 단정형으로 쓰라")
    return probs
