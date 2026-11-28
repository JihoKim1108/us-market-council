"""Pydantic v2 models for anchors and every LLM output."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Op = Literal[">", "<", ">=", "<="]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- anchors
class Anchor(Strict):
    anchor_id: str
    series_key: str
    fred_id: str
    label_ko: str
    value: float | None
    unit: str
    decimals: int
    display: str
    obs_date: str | None
    fetched_at_utc: str | None
    source_url: str
    frequency: Literal["daily", "weekly", "monthly", "quarterly"]
    freshness: Literal["fresh", "stale", "unavailable"]
    derived: bool = False
    note_ko: str = ""


# ---------------------------------------------------------------- brief
class BriefEvent(Strict):
    date: str = Field(description="YYYY-MM-DD")
    title_ko: str
    summary_ko: str = Field(description="2문장 이내, 의역")
    category: Literal["연준", "물가·고용", "재정·정치", "지정학", "에너지", "기업 실적", "AI 투자", "기타"]
    source_url: str
    source_name: str


class Brief(Strict):
    as_of: str
    events: list[BriefEvent] = Field(min_length=1, max_length=12)


# ---------------------------------------------------------------- rounds
class Evidence(Strict):
    anchor_id: str
    interpretation_ko: str


class Falsifier(Strict):
    anchor_id: str
    op: Op
    threshold: float
    horizon_weeks: int = Field(ge=1, le=52)
    meaning_ko: str


class HorizonViews(Strict):
    short_1_4w_ko: str
    mid_3_12m_ko: str


class Claim(Strict):
    claim_id: str
    text_ko: str


class R1Output(Strict):
    score: int = Field(ge=-5, le=5)
    stance_label_ko: str
    core_thesis_ko: str
    evidence: list[Evidence] = Field(min_length=3, max_length=6)
    key_risks_ko: list[str] = Field(min_length=2, max_length=4)
    falsifiers: list[Falsifier] = Field(min_length=2, max_length=4)
    horizon_views: HorizonViews
    confidence: float = Field(ge=0, le=1)
    claims: list[Claim] = Field(min_length=3, max_length=5)


class Rebuttal(Strict):
    target_agent: str
    target_claim_id: str
    argument_ko: str
    evidence_anchor_ids: list[str] = Field(min_length=1, max_length=4)


class R2Output(Strict):
    rebuttals: list[Rebuttal] = Field(min_length=1, max_length=2)
    concessions_ko: list[str] = Field(max_length=2)


class Relation(Strict):
    agent: str
    reason_ko: str


class RebuttalResponse(Strict):
    from_agent: str
    claim_id: str
    verdict: Literal["수용", "부분 수용", "불수용"]
    note_ko: str = Field(description="1문장: 무엇을 받아들였거나 왜 거절했는지")


class R3Output(Strict):
    final_score: int = Field(ge=-5, le=5)
    changed: bool
    reason_ko: str
    falsifiers: list[Falsifier] = Field(min_length=2, max_length=4)
    agrees_with: list[Relation] = Field(max_length=6)
    disagrees_with: list[Relation] = Field(max_length=6)
    responses: list[RebuttalResponse] = Field(max_length=8, description="받은 반박마다 정확히 1개")


# ---------------------------------------------------------------- CIO
class ConsensusItem(Strict):
    title_ko: str
    detail_ko: str
    supporting_agents: list[str] = Field(min_length=1, max_length=7)


class ConflictItem(Strict):
    axis_title_ko: str
    side_a_agents: list[str] = Field(min_length=1)
    side_b_agents: list[str] = Field(min_length=1)
    detail_ko: str


class TermView(Strict):
    title_ko: str
    detail_ko: str
    tag_ko: str


class WatchItem(Strict):
    title_ko: str
    anchor_id: str
    op: Op
    threshold: float
    why_ko: str


class CIOOutput(Strict):
    regime_label_ko: str
    consensus: list[ConsensusItem] = Field(min_length=2, max_length=3)
    conflicts: list[ConflictItem] = Field(min_length=2, max_length=3)
    short_term: TermView
    mid_term: TermView
    watchlist: list[WatchItem] = Field(min_length=3, max_length=5)
    what_would_change_view_ko: str
    one_line_summary_ko: str


# ---------------------------------------------------------------- fidelity
class FidelityAnswer(Strict):
    answer_ko: str


class FidelityJudgement(Strict):
    verdict: Literal["consistent", "partially", "inconsistent"]
    rationale_ko: str
