# CIO 종합 ({{ run_date }})

## 앵커 표 (유일한 숫자 출처)
{{ anchors_table }}

## 맥락 브리프
{{ brief_text }}

## 코드가 계산한 집계 (LLM이 계산하지 않음)
{{ stats_text }}

## 지난 회차 반증 조건 점검
{{ falsifier_text }}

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
- 위원 id: {{ agent_ids }}
