"""Issue calendar: weekly slots, missing issues and the real interval between issues (D-031)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from council.config import CONFIG_DIR, load_yaml

KST = timezone(timedelta(hours=9))
SLOT_HOUR, SLOT_MIN = 8, 17          # Saturday 08:17 KST (weekly.yml cron)
GRACE_HOURS = 6                      # Actions cron delays plus the run itself
WEEK_DAYS = range(6, 9)              # only 6-8 day gaps are called "지난주"


def _d(s: str | date) -> date:
    return s if isinstance(s, date) else date.fromisoformat(s)


def gap(prev: str | None, cur: str) -> dict | None:
    """Wording for the previous issue: '지난주' only when it really is about a week ago."""
    if not prev:
        return None
    p, days = _d(prev), (_d(cur) - _d(prev)).days
    weekly = days in WEEK_DAYS
    return {"prev": prev, "days": days, "weekly": weekly,
            "label": "지난주" if weekly else f"직전 회차({p.month}/{p.day}, {days}일 전)"}


def covered(slot: date, dates: list[str]) -> bool:
    """A Saturday slot is covered by an issue dated Friday (UTC date of an on-time run) to Monday."""
    return any(slot - timedelta(days=1) <= _d(d) <= slot + timedelta(days=2) for d in dates)


def missing(dates: list[str]) -> list[dict]:
    """Saturdays between the first and the latest issue without one, with the recorded cause if any."""
    if not dates:
        return []
    causes = {str(x["date"]): x for x in load_yaml(CONFIG_DIR / "missed_issues.yaml").get("missed", [])}
    first, last = _d(min(dates)), _d(max(dates))
    slot = first + timedelta(days=(5 - first.weekday()) % 7)
    out = []
    while slot <= last:
        if not covered(slot, dates):
            c = causes.get(slot.isoformat(), {})
            out.append({"date": slot.isoformat(), "label": f"{slot.month}/{slot.day} 발행 없음",
                        "reason": c.get("reason_ko") or "사유 확인 안 됨", "url": c.get("source_url")})
        slot += timedelta(days=7)
    return out


def overdue(dates: list[str], now: datetime) -> dict | None:
    """The latest Saturday slot whose deadline has passed without an issue."""
    k = now.astimezone(KST)
    slot = k.date() - timedelta(days=(k.weekday() - 5) % 7)
    due = datetime(slot.year, slot.month, slot.day, SLOT_HOUR, SLOT_MIN, tzinfo=KST)
    if k < due + timedelta(hours=GRACE_HOURS):
        slot, due = slot - timedelta(days=7), due - timedelta(days=7)
    if covered(slot, dates) or any(_d(d) >= slot for d in dates):
        return None
    return {"slot": slot.isoformat(), "due": due.strftime("%Y-%m-%d %H:%M KST"), "last": max(dates) if dates else None,
            "late_hours": int((k - due).total_seconds() // 3600)}
