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
            vals |= {(v * 1000, "count"), (abs(v) * 1000, "count"), (v, "any"), (abs(v), "any")}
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
    if not kinds_compatible(token_kind(tok), cand.kind):
        return False
    x = abs(tok.scaled)
    c = abs(cand.value)
    tol = tok.step / 2 + 1e-9 * max(1.0, c)
    if abs(x - c) > tol:
        return False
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


def mark_unverified(obj: BaseModel, violations: list[Violation]) -> BaseModel:
    """Prefix each offending sentence with the unverified marker."""
    data = obj.model_dump()
    for v in violations:
        _apply_mark(data, v.path, v.sentence)
    return type(obj).model_validate(data)


def _apply_mark(data: Any, path: str, sentence: str) -> None:
    parts = re.findall(r"[^.\[\]]+|\[\d+\]", path)
    cur = data
    for p in parts[:-1]:
        cur = cur[int(p[1:-1])] if p.startswith("[") else cur[p]
    last = parts[-1]
    key: Any = int(last[1:-1]) if last.startswith("[") else last
    text = cur[key]
    if sentence and sentence in text and f"{UNVERIFIED_MARK}] {sentence}" not in text:
        cur[key] = text.replace(sentence, f"[{UNVERIFIED_MARK}] {sentence}", 1)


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
