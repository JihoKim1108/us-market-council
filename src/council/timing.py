"""Timing rules for narratives (B1, applied to the US report).

- Each anchor carries `released_at`: daily market data = observation date; monthly/quarterly macro
  releases = the official release date from config/calendar.yaml (matched by indicator and period);
  FactSet = edition date. Unknown stays None ("발표일 미상").
- Report week = Monday–Friday containing the run date (a Saturday run covers the week just ended).
- Checker: explicit dates in narrative text must be a date the inputs actually contain (anchor
  observation/release dates, calendar dates, brief event dates, the run date and week bounds);
  "이번 주/지난주 + 발표·결정" must be backed by an anchor of that sentence's evidence released in that week.
Failing sentences go through the same regenerate → deterministic replacement path as numbers (RV-04).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from council.schemas import Anchor
from council.validate import Violation, _anchor_ids_in, _path_parts, iter_text_fields

DATE_PATTERNS = [
    re.compile(r"(?<!\d)(?:(\d{4})년\s*)?(\d{1,2})월\s*(\d{1,2})일"),
    re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)"),
]
RELEASE_VERB = r"(발표|공개|나온|나왔|결정|집계|확인된|발표된|공표)"
NEGATION = r"(없|않|예정|앞두|대기|기다리|전망)"


def report_week(run_date: date) -> tuple[date, date]:
    mon = run_date - timedelta(days=run_date.weekday())
    return mon, mon + timedelta(days=4)


def _quarter(d: str) -> str:
    return f"{d[:4]}Q{(int(d[5:7]) - 1) // 3 + 1}"


def annotate_released(anchors: list[Anchor], cal: dict[str, Any] | None) -> list[Anchor]:
    """Fill released_at where it is not set yet (B1)."""
    events = (cal or {}).get("events", [])
    out = []
    for a in anchors:
        if a.released_at or a.obs_date is None:
            out.append(a)
            continue
        rel = None
        if a.frequency == "daily":
            rel = a.obs_date
        else:
            per = _quarter(a.obs_date) if a.frequency == "quarterly" else a.obs_date[:7]
            for e in events:
                if e.get("period") == per and any(a.anchor_id == r or a.anchor_id.startswith(r + "_")
                                                  or r.startswith(a.series_key) for r in e.get("related_anchor_ids", [])):
                    rel = e["date_et"]
                    break
        out.append(a.model_copy(update={"released_at": rel}))
    return out


@dataclass
class TimingContext:
    run_date: date
    anchors: dict[str, Anchor]
    allowed_dates: set[str] = field(default_factory=set)

    @classmethod
    def build(cls, run_date: date, anchors: list[Anchor], cal: dict[str, Any] | None = None,
              brief: dict | None = None) -> "TimingContext":
        allowed = {run_date.isoformat()}
        mon, fri = report_week(run_date)
        allowed |= {(mon + timedelta(days=k)).isoformat() for k in range(-7, 7)}
        for a in anchors:
            allowed |= {d for d in (a.obs_date, a.released_at) if d}
        for e in (cal or {}).get("events", []):
            allowed |= {d for d in (e.get("date_et"), e.get("date_kst")) if d}
        for e in (brief or {}).get("events", []) or []:
            if e.get("date"):
                allowed.add(str(e["date"])[:10])
        return cls(run_date, {a.anchor_id: a for a in anchors}, allowed)

    def resolve(self, y: str, m: str, d: str) -> str | None:
        try:
            if y:
                return date(int(y), int(m), int(d)).isoformat()
            best = None
            for yy in (self.run_date.year - 1, self.run_date.year, self.run_date.year + 1):
                c = date(yy, int(m), int(d))
                if best is None or abs((c - self.run_date).days) < abs((best - self.run_date).days):
                    best = c
            return best.isoformat() if best else None
        except ValueError:
            return None


def _released_in(a: Anchor | None, lo: date, hi: date) -> bool:
    return bool(a and a.released_at and lo.isoformat() <= a.released_at <= hi.isoformat())


def sentence_problems(sentence: str, ids: list[str], tc: TimingContext) -> list[str]:
    probs = []
    for pat in DATE_PATTERNS:
        for m in pat.finditer(sentence):
            iso = tc.resolve(*m.groups())
            if iso and iso not in tc.allowed_dates:
                probs.append(f"날짜 '{m.group(0)}'(입력 자료에 없는 날짜)")
    mon, fri = report_week(tc.run_date)
    rel_ids = [i for i in ids if i in tc.anchors]
    if rel_ids:
        if re.search(r"이번\s*주[^.]{0,20}" + RELEASE_VERB, sentence) and not re.search(NEGATION, sentence):
            if not any(_released_in(tc.anchors[i], mon, fri) for i in rel_ids):
                probs.append("'이번 주' 발표 표현(근거 앵커의 발표일이 이번 주가 아님)")
        if re.search(r"지난\s*주[^.]{0,20}" + RELEASE_VERB, sentence) and not re.search(NEGATION, sentence):
            if not any(_released_in(tc.anchors[i], mon - timedelta(days=7), fri - timedelta(days=7)) for i in rel_ids):
                probs.append("'지난주' 발표 표현(근거 앵커의 발표일이 지난주가 아님)")
    return probs


def timing_violations(obj: Any, tc: TimingContext) -> list[Violation]:
    data = obj.model_dump() if hasattr(obj, "model_dump") else obj
    out: list[Violation] = []
    for path, text in iter_text_fields(data):
        cur: Any = data
        ids: list[str] = _anchor_ids_in(data)
        for p in _path_parts(path)[:-1]:
            cur = cur[int(p[1:-1])] if p.startswith("[") else cur[p]
            ids = _anchor_ids_in(cur) + ids
        seen = set()
        for m in re.finditer(r"(?:[^.!?。\n]|(?<=\d)\.(?=\d))+[.!?。]?", text):
            s = m.group(0).strip()
            if not s or s in seen:
                continue
            seen.add(s)
            for prob in sentence_problems(s, ids, tc):
                out.append(Violation(path, prob, s))
    return out
