"""The single number formatter (RV-05).

Every number shown on the site — anchor values, changes, falsifier/trigger thresholds,
distances, scenario conditions, table cells and chart labels — goes through this module.

Rules
- unit "%"  -> "4.85%"          unit "%p" -> "0.25%p"        unit "bp" -> "+12bp"
- unit "건" -> "240,000건"      unit "천 명" -> "+119천 명"   unit "달러/배럴" -> "$58.20"
- unit "index"/"pt"/"" -> "6,849.09"   unit "배" -> "21.4배"   unit "달러" -> "$423.20"   unit "개" -> "52개"
- thousands separator always; negative sign is U+2212 "−"; "+" only when signed=True
- decimals come from the anchor (display precision); a threshold keeps up to 2 extra
  decimals only when it really has them (4.125 on a 2-decimal anchor -> "4.125%")
- never prints a bare Python float repr such as "240000.0" or "-2.0"
"""
from __future__ import annotations

from typing import Any

MINUS = "−"
NA = "산출 불가"

# anchors whose values are changes (always shown with a sign)
CHANGE_MARKERS = ("_chg", "_mom", "from_52w", "_4w_pct", "_rev_4w")


def _num(value: float, decimals: int, signed: bool) -> str:
    v = round(float(value), decimals)
    if v == 0:
        v = 0.0  # no "-0.0"
    body = f"{abs(v):,.{decimals}f}"
    if v < 0:
        return MINUS + body
    if signed and v > 0:
        return "+" + body
    return body


def fmt_value(value: float | None, unit: str, decimals: int, signed: bool = False) -> str:
    """Format one value in its unit. None -> '산출 불가'."""
    if value is None:
        return NA
    s = _num(value, decimals, signed)
    if unit in ("index", "pt", ""):
        return s
    if unit in ("달러/배럴", "달러"):
        return (s[0] + "$" + s[1:]) if s[0] in "+" + MINUS else "$" + s
    if unit in ("bp", "%", "%p", "건", "배", "개"):
        return s + unit
    if unit == "천 명":
        return s + "천 명"
    return s + unit


def is_change_anchor(anchor_id: str) -> bool:
    return any(m in anchor_id for m in CHANGE_MARKERS)


def _get(a: Any, k: str, default: Any = None) -> Any:
    if a is None:
        return default
    if isinstance(a, dict):
        return a.get(k, default)
    return getattr(a, k, default)


def threshold_decimals(value: float, base: int) -> int:
    """Display precision of the anchor; one or two more digits only when the threshold
    really has them (4.125 on a 2-decimal anchor). Unrounded floats fall back to `base`."""
    for d in range(base, base + 3):
        if abs(round(value, d) - value) < 1e-9:
            return d
    return base


def fmt_threshold(value: float | None, anchor: Any) -> str:
    """A falsifier/trigger/watch threshold in the unit and precision of its anchor."""
    if value is None:
        return NA
    if anchor is None:
        return _num(value, threshold_decimals(float(value), 0), False)
    dec = threshold_decimals(float(value), int(_get(anchor, "decimals", 2)))
    return fmt_value(value, _get(anchor, "unit", ""), dec, signed=is_change_anchor(_get(anchor, "anchor_id", "")))


def fmt_distance(value: float | None, anchor: Any) -> str:
    """Signed distance between a threshold and the current value, in the anchor's unit."""
    if value is None:
        return "-"
    dec = int(_get(anchor, "decimals", 2)) if anchor is not None else 2
    return fmt_value(value, _get(anchor, "unit", "") if anchor is not None else "", dec, signed=True)


def fmt_score(s: int | float | None) -> str:
    """Committee/agent score on the -5..+5 scale."""
    if s is None:
        return "-"
    if s == 0:
        return "0"
    if isinstance(s, int):
        return _num(s, 0, True)
    return _num(s, 2, True)


def fmt_plain(value: float | None, decimals: int = 2, signed: bool = False) -> str:
    """Unitless statistic (stdev, matrix cell, confidence)."""
    if value is None:
        return "-"
    return _num(value, decimals, signed)


def fmt_pct_rate(rate: float | None) -> str:
    """Hit rate 0..1 -> '67%'."""
    if rate is None:
        return "-"
    return f"{round(rate * 100):.0f}%"


def fmt_int(n: int | float | None) -> str:
    if n is None:
        return "-"
    return f"{int(round(n)):,}"


def fmt_usd(x: float | None) -> str:
    if x is None:
        return "-"
    return f"${x:,.2f}"
