# CIO 종합 ({{ run_date }})

## 앵커 표 (유일한 숫자 출처)
{{ anchors_table }}

"⚠ 이후 변동 있음"이 붙은 앵커의 값을 인용하면 관측일 이후 크게 움직였다는 보도도 함께 쓴다.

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

## 향후 7일 공식 발표 일정 (config/calendar.yaml, 코드 선택)
{{ events_text }}

## 지난 회차 이벤트 시나리오 판정 (코드 판정)
{{ scenario_check_text }}

## 이벤트 조건부 시나리오 (event_scenarios)
- 위 일정 표의 핵심 이벤트별로 최대 3개. 일정이 없으면 빈 목록. FOMC가 있으면 반드시 포함한다.
- 각 이벤트마다 결과 A와 B 두 갈래: 같은 anchor_id(이벤트의 관련 앵커)에 반대 방향 조건(하나는 >/>=, 하나는 </<=). 하향 임계값은 상향 임계값보다 크면 안 된다(둘 사이는 "기존 시각 유지" 구간).
- changes: 그 결과가 나오면 바뀌는 자산군 시각(asset, horizon, new_view). new_view는 위 asset_calls의 현재 시각과 달라야 한다. 유지면 빈 목록이지만 A·B 중 최소 한쪽은 변화가 있어야 한다.
- 다음 회차에 코드가 실제 앵커 값으로 어느 갈래가 일어났는지, 시각이 시나리오대로 바뀌었는지 채점한다.
- 시장 예상치(컨센서스) 숫자는 쓰지 않는다. 임계값은 직전 값 기준으로 정한다.
