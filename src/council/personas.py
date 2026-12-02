"""Persona card loading, validation and quote registry (REQ-04)."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any

import jsonschema

from council.config import PERSONA_DIR, agent_ids, load_yaml

MAX_QUOTE_WORDS = 15


@lru_cache(maxsize=1)
def card_schema() -> dict:
    return json.loads((PERSONA_DIR / "schema.json").read_text(encoding="utf-8"))


def load_card(agent_id: str) -> dict[str, Any]:
    return load_yaml(PERSONA_DIR / f"{agent_id}.yaml")


@lru_cache(maxsize=1)
def all_cards() -> dict[str, dict[str, Any]]:
    return {a: load_card(a) for a in agent_ids()}


def load_fidelity(agent_id: str) -> dict[str, Any]:
    return load_yaml(PERSONA_DIR / "fidelity" / f"{agent_id}.yaml")


def word_count(text: str) -> int:
    return len([w for w in re.split(r"\s+", text.strip()) if w])


def card_problems(card: dict[str, Any], valid_anchor_ids: set[str] | None = None) -> list[str]:
    """Return a list of rule violations beyond the JSON schema."""
    problems: list[str] = []
    try:
        jsonschema.validate(card, card_schema())
    except jsonschema.ValidationError as e:
        problems.append(f"schema: {e.message} at {list(e.absolute_path)}")
        return problems
    src_ids = [s["id"] for s in card["sources"]]
    if len(set(src_ids)) != len(src_ids):
        problems.append("duplicate source ids")
    if len(src_ids) < 5:
        problems.append("fewer than 5 sources")
    primary = [s for s in card["sources"] if s.get("primary")]
    if len(primary) < 5:
        problems.append(f"fewer than 5 primary sources ({len(primary)})")
    recent = [s for s in primary if str(s["date"])[:4] in ("2025", "2026")]
    if len(recent) < 2:
        problems.append("fewer than 2 primary sources dated 2025-2026")
    primary_ids = {s["id"] for s in primary}
    for i, st in enumerate(card["recent_public_stance"]):
        if not set(st["source_ids"]) & primary_ids:
            problems.append(f"recent_public_stance[{i}] cites no primary source")
    known = set(src_ids)
    def check_refs(where: str, ids: list[str]) -> None:
        for sid in ids:
            if sid not in known:
                problems.append(f"{where}: unknown source id {sid}")
    for i, b in enumerate(card["core_beliefs"]):
        check_refs(f"core_beliefs[{i}]", b["source_ids"])
    for i, r in enumerate(card["decision_rules"]):
        check_refs(f"decision_rules[{i}]", r.get("source_ids", []))
    for i, s in enumerate(card["recent_public_stance"]):
        check_refs(f"recent_public_stance[{i}]", s["source_ids"])
    for s in card["sources"]:
        q = s.get("quote")
        if q is not None and word_count(q) >= MAX_QUOTE_WORDS:
            problems.append(f"quote in {s['id']} has >= {MAX_QUOTE_WORDS} words")
    if valid_anchor_ids is not None:
        for ind in card["indicators_watched"]:
            if ind["anchor_id"] != "unmapped" and ind["anchor_id"] not in valid_anchor_ids:
                problems.append(f"indicators_watched: unknown anchor {ind['anchor_id']}")
    lo, hi = card["scoring_tendency"]["typical_range"]
    if lo > hi:
        problems.append("scoring_tendency range inverted")
    return problems


def registered_quotes(agent_id: str | None = None) -> list[str]:
    """Verbatim quotes registered in card sources. Only these may appear in quotation marks."""
    cards = all_cards()
    ids = [agent_id] if agent_id else list(cards)
    return [s["quote"] for a in ids for s in cards[a]["sources"] if s.get("quote")]


def card_prompt_text(card: dict[str, Any]) -> str:
    """Compact card rendering used in system prompts."""
    lines = [f"# {card['label_ko']} — {card['framework_ko']} (근거: {card['name_en']}의 공개 저작) — 렌즈: {card['lens']}",
             f"소속: {card['affiliation']}", "## 핵심 신념"]
    lines += [f"- {b['text_ko']} [{', '.join(b['source_ids'])}]" for b in card["core_beliefs"]]
    lines.append("## 주시 지표 (anchor_id)")
    lines += [f"- {i['name_ko']}: {i['anchor_id']}" for i in card["indicators_watched"]]
    lines.append("## 판단 규칙")
    lines += [f"- 만약 {r['if_ko']} → {r['then_ko']}" for r in card["decision_rules"]]
    lines.append("## 알려진 편향(공정하게 인지할 것)")
    lines += [f"- {b}" for b in card["known_biases"]]
    lines.append("## 견해를 바꾸는 조건")
    lines += [f"- {w}" for w in card["what_changes_mind"]]
    lines.append("## 최근 공개 입장")
    lines += [f"- {s['date']}: {s['summary_ko']}" for s in card["recent_public_stance"]]
    st = card["scoring_tendency"]
    lines.append(f"## 점수 경향: 평소 {st['typical_range'][0]}~{st['typical_range'][1]} — {st['rationale_ko']}")
    lines.append(f"## 어조: {card['voice_notes']}")
    return "\n".join(lines)
