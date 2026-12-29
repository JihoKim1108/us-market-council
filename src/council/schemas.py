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
    source_name: str = "FRED"
    later_ko: str = ""              # 관측일 뒤에 보도된 같은 지표의 큰 변동(D-032). 없으면 빈 문자열
    released_at: str | None = None   # 발표·결정일(B1). 일별 시장 데이터는 관측일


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


class MoveReason(Strict):
    move_id: str
    found: bool = Field(description="출처를 열어 확인했으면 true")
    reason_ko: str = Field(description="1~2문장. 확인하지 못했으면 빈 문자열")
    date: str = Field(description="기사 날짜 YYYY-MM-DD 또는 빈 문자열")
    source_url: str
    source_name: str


class MoveReasons(Strict):
    reasons: list[MoveReason] = Field(max_length=8)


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


AssetId = Literal["us_equity", "ust_long", "cash_short", "hy_credit", "usd"]
Horizon = Literal["short", "mid"]


class AssetView(Strict):
    asset: AssetId
    horizon: Horizon
    view: Literal["확대", "중립", "축소", "기권"]
    confidence: float = Field(ge=0, le=1, description="기권이면 0")
    rationale_ko: str = Field(description="1~2문장. 기권이면 프레임워크상 판단 근거가 없는 이유")
    evidence_anchor_ids: list[str] = Field(max_length=3, description="기권이 아니면 1개 이상")
    falsifier: Falsifier | None = Field(description="기권이 아니면 필수: 이 시각이 틀렸다고 볼 조건")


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
    asset_views: list[AssetView] = Field(min_length=10, max_length=10,
                                         description="자산군 5개 x 기간 2개(short, mid) 각각 정확히 1개")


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
    asset_views: list[AssetView] = Field(min_length=10, max_length=10, description="R3 최종 자산군 시각 10개")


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


class AssetTrigger(Strict):
    anchor_id: str
    op: Op
    threshold: float
    new_view: Literal["확대", "중립", "축소"]
    meaning_ko: str


class AssetCall(Strict):
    asset: AssetId
    horizon: Horizon
    view: Literal["확대", "중립", "축소", "판단 보류"]
    rationale_ko: str = Field(description="1~2문장, 근거의 질로 판단")
    majority_note_ko: str = Field(description="위원 다수 시각과 다르면 그 이유, 같으면 빈 문자열")
    trigger: AssetTrigger = Field(description="이 시각을 바꿀 기계 판독형 조건")


class ScenarioChange(Strict):
    asset: AssetId
    horizon: Horizon
    new_view: Literal["확대", "중립", "축소"]


class ScenarioBranch(Strict):
    label: Literal["A", "B"]
    anchor_id: str = Field(description="이벤트 결과를 판정할 앵커(이벤트의 관련 앵커 중 하나)")
    op: Op
    threshold: float
    outcome_ko: str = Field(description="이 결과가 무엇을 뜻하는지 1문장")
    changes: list[ScenarioChange] = Field(max_length=3, description="이 결과면 바뀌는 자산군 시각. 유지면 빈 목록")


class EventScenario(Strict):
    event_id: str = Field(description="향후 7일 일정 표의 event_id")
    branches: list[ScenarioBranch] = Field(min_length=2, max_length=2, description="A와 B: 같은 앵커의 반대 방향 조건")


class PlainReason(Strict):
    title_ko: str = Field(description="이유를 한 문장으로, 25자 안팎")
    detail_ko: str = Field(description="쉬운 말로 1~2문장")


class PlainText(Strict):
    """What the first screen shows, in everyday Korean."""
    headline_ko: str = Field(description="결론 한 문장, 숫자와 전문용어 없이 40자 이내")
    summary_ko: str = Field(description="무엇이 좋고 무엇이 걸리는지, 그래서 어떻게 볼지 2문장")
    reasons: list[PlainReason] = Field(min_length=3, max_length=3)
    question_ko: str = Field(description="conflicts 첫 항목을 질문 한 문장으로")
    side_a_ko: str = Field(description="conflicts 첫 항목 A 진영의 주장 1~2문장")
    side_b_ko: str = Field(description="conflicts 첫 항목 B 진영의 주장 1~2문장")


class CIOOutput(Strict):
    regime_label_ko: str
    consensus: list[ConsensusItem] = Field(min_length=2, max_length=3)
    conflicts: list[ConflictItem] = Field(min_length=2, max_length=3)
    short_term: TermView
    mid_term: TermView
    watchlist: list[WatchItem] = Field(min_length=3, max_length=5)
    what_would_change_view_ko: str
    one_line_summary_ko: str
    asset_calls: list[AssetCall] = Field(min_length=10, max_length=10, description="자산군 5개 x 기간 2개")
    event_scenarios: list[EventScenario] = Field(max_length=3, description="향후 7일 핵심 이벤트별 결과 A/B 시나리오")
    plain: PlainText = Field(description="첫 화면에 그대로 싣는 쉬운 설명")


# ---------------------------------------------------------------- fidelity
class FidelityAnswer(Strict):
    answer_ko: str


class FidelityJudgement(Strict):
    verdict: Literal["consistent", "partially", "inconsistent"]
    rationale_ko: str


# ---------------------------------------------------------------- paper fund (docs/fund/DESIGN.md)
class Exit(Strict):
    anchor_id: str
    op: Op
    threshold: float
    meaning_ko: str = Field(description="이 조건이 되면 왜 판단을 다시 하는지 1문장")


class FundJudgement(Strict):
    dial: Literal[-1, -0.5, 0, 0.5, 1]
    reason_ko: str = Field(description="이 값을 고른 이유 2문장 이내. 쉬운 말")
    against_ko: str = Field(description="내 판단에 대한 가장 강한 반대 근거 1문장")
    evidence_anchor_ids: list[str] = Field(min_length=1, max_length=4)
    exits: list[Exit] = Field(min_length=1, max_length=3)
    lesson_ko: str = Field(description="지난 판단에서 배운 점 1문장. 지난 판단이 없으면 빈 문자열")


class FundReview(Strict):
    objection_ko: str = Field(description="이번 비중 변경이 틀릴 수 있는 가장 큰 이유 2문장 이내")
    evidence_anchor_ids: list[str] = Field(min_length=1, max_length=4)
    verdict: Literal["그대로", "절반만"]


# ---------------------------------------------------------------- weekly report and committee reading (council.weekly)
class WeeklyText(Strict):
    headline_ko: str = Field(description="이번 주에 함께 일어난 일을 묶은 한 문장, 40자 이내")
    lead_ko: str = Field(description="이번 주를 요약하는 2문장")
    points_ko: list[str] = Field(min_length=3, max_length=3, description="핵심 사실 3개, 각각 1~2문장")
    rates_ko: str = Field(description="금리와 물가 2~4문장")
    growth_ko: str = Field(description="고용과 경기 2~4문장")
    earnings_ko: str = Field(description="기업 이익과 주가 수준 2~4문장")
    credit_ko: str = Field(description="신용, 변동성, 달러, 유가 2~4문장")


class WeeklyView(Strict):
    tone: Literal["긍정", "중립", "경계"]
    read_ko: str = Field(description="보고서를 읽은 결론 한 문장, 45자 이내")
    focus_ko: str = Field(description="보고서에서 가장 중요하게 본 사실과 그 뜻 2문장")
    worry_ko: str = Field(description="이 해석이 틀렸다면 무엇 때문일지 1문장")
    evidence_anchor_ids: list[str] = Field(min_length=1, max_length=3)


class WeeklyCouncil(Strict):
    headline_ko: str = Field(description="위원들의 해석을 묶은 한 문장, 45자 이내")
    common_ko: str = Field(description="여러 위원이 함께 본 점 2문장 이내")
    question_ko: str = Field(description="가장 크게 갈린 점을 질문 한 문장으로")
    side_a_ko: str
    side_a_agents: list[str] = Field(min_length=1, max_length=6)
    side_b_ko: str
    side_b_agents: list[str] = Field(min_length=1, max_length=6)
