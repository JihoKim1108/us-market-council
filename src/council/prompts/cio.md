# CIO 종합 ({{ run_date }})

## 앵커 표 (유일한 숫자 출처)
{{ anchors_table }}

## 맥락 브리프
{{ brief_text }}

## 코드가 계산한 집계 (LLM이 계산하지 않음)
{{ stats_text }}

## 지난 회차 반증 조건 점검
{{ falsifier_text }}

## 자산군 정의
{{ assets_text }}

## 위원 최종(R3) 자산군 시각 분포 (코드 집계)
{{ asset_dist_text }}

## R1 (블라인드)
{{ r1_text }}

## R2 (반박)
{{ r2_text }}

## R3 (수정·동의 관계)
{{ r3_text }}

## 출력 요구
- regime_label_ko: 현재 국면 라벨
- consensus 2~3개(지지 에이전트 4명 이상, 위원 id 사용), conflicts 2~3개
- short_term(1~4주), mid_term(3~12개월): title_ko/detail_ko/tag_ko
- watchlist 3~5개, what_would_change_view_ko, one_line_summary_ko
- asset_calls: 자산군 5개 × 기간 2개 = 정확히 10개. view는 확대/중립/축소/판단 보류(판단 위원 부족 등).
  다수결이 아니라 근거의 질로 정하되, 위 분포의 '다수'와 다르면 majority_note_ko에 이유를 반드시 쓴다(같으면 빈 문자열).
  trigger: 이 시각을 바꿀 기계 판독형 조건(anchor_id + op + threshold + new_view + meaning_ko), new_view는 현재 view와 달라야 한다.
- 위원 id: {{ agent_ids }}
