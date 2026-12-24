# METHODOLOGY

US Market Council이 숫자를 모으고, 토론하고, 검증하는 방식. 대시보드의 `methodology.html`은 이 문서를 사용자용으로 요약한 페이지다.

## 데이터

- **소스**: 거시 지표는 FRED, S&P 500 선행 P/E와 이익 지표는 FactSet Earnings Insight 공개 PDF의 숫자(`src/council/data/`, D-030)다. FRED는 키 없는 CSV 엔드포인트 `https://fred.stlouisfed.org/graph/fredgraph.csv?id=<ID>` (`src/council/data/fred.py`). 헤더(`observation_date`/`DATE`)와 결측값(`.`/빈칸)을 모두 처리한다. 타임아웃 40초, 지수 백오프 3회. `FRED_API_KEY`가 있으면 공식 API를 대안 경로로 쓴다.
- **시리즈**: `config/indicators.yaml`의 22개. 파생 앵커(전월비·전년비·1주/4주 변화(bp·%)·4주 평균·52주 고점 대비·전월 대비 증감)는 `src/council/data/anchors.py`가 계산한다. FactSet 지표까지 합쳐 2026-12-24 회차는 54개다(회차별 개수는 `anchors.json`). 달러 지수의 1주·4주 변화율 2개는 다음 회차부터 더해진다(D-032).
- **앵커 필드**: `anchor_id, label_ko, value, unit, decimals, display, obs_date, fetched_at_utc, source_url, frequency, freshness, derived, note_ko`.
- **신선도**: 관측 기간 종료일부터 일간 5영업일, 주간 14일, 월간 45일, 분기 120일 이내면 `fresh`, 넘으면 `stale`, 값이 없으면 `unavailable`.
- **결측 기준월**: 전년비 기준월이 FRED에 없으면(2025-10 CPI 공백) "산출 불가". 보간하지 않는다.
- **제외 지표**: 애널리스트별 이익 추정치 상향·하향 건수, 시장 확산도, 투자심리 설문(AAII 등). 무료 공개 출처가 없어 넣지 않고 화면의 "데이터 한계"에 표시한다. 선행 P/E와 선행 EPS는 제외 지표가 아니다. FactSet 값을 쓰고, 이익 수정 방향과 위험 프리미엄은 대용치라고 적는다.

## 페르소나

- 카드(`personas/<id>.yaml`)는 공개 1차 출처(본인 메모·리서치·칼럼·저서 공식 페이지)를 우선해 작성했다. 스키마는 `personas/schema.json`.
- 모든 `core_beliefs`·`decision_rules`·`recent_public_stance`는 카드 `sources`의 id를 참조한다.
- 인용: 카드·출력 모두 원문 직접 인용은 출처당 1회·15단어 미만, 카드에 등록된 것만 허용. 나머지는 의역.
- 에이전트는 "공개 저작 기반 프레임워크 적용 · 본인 견해 아님"으로 표기하고 이니셜 아바타만 쓴다.
- 충실도 테스트(`src/council/fidelity.py`): 1인당 3문항, 공개 저작으로 답이 확인되는 질문. 에이전트 답변을 LLM 판정자가 `consistent/partially/inconsistent`로 판정. 통과 기준은 1인당 `inconsistent` 0개, `consistent` 2개 이상.

## 토론 프로토콜

1. **반증 점검**: 직전 회차의 모든 R3 반증 조건과 CIO 관전 포인트를 새 앵커 값과 비교(`src/council/falsifiers.py`) → `triggered / not_triggered / no_data`.
2. **맥락 브리프**: `claude -p` 1회, WebSearch·WebFetch만 허용. 7~14일 범위·출처 URL이 있는 사건만 남긴다. 실패하면 브리프 없이 진행하고 배너.
3. **R1 블라인드**: 7개 에이전트 병렬(동시 3). 입력은 앵커 표, 브리프, 자기 카드, 지난 회차 자기 결론, 반증 점검 결과. 다른 에이전트 출력은 넣지 않는다.
4. **R2 반박**: R1 점수 내림차순(동점은 설정 순서)으로 1↔7, 2↔6, 3↔5. 4위는 양 끝 진영 각각의 가장 약한 주장 1개씩. 지정 상대·존재하는 claim_id인지 코드가 검사.
5. **R3 수정**: 자기 R1 + 받은 반박 전부 → 최종 점수, 변경 여부·이유, 최종 반증 조건, 공감·충돌 목록, 그리고 받은 반박마다 정확히 1개의 `responses` 항목(`from_agent`, `claim_id`, `verdict`: 수용/부분 수용/불수용, `note_ko` 1문장). 코드가 받은 반박 목록과 1:1로 맞는지 검사하고(`validate.response_problems`), 어긋나면 재생성한다. 이 필드는 2026-11-28 공개 회차 이후 실행부터 채워진다.
6. **집계(코드)**: 평균·중앙값·모집단 표준편차·범위·R1→R3 이동량·스탠스 라벨(평균 구간 고정 규칙)·7×7 동의 행렬.
   - 동의 행렬: `explicit(a,b)` = a→b, b→a 관계(공감 +1, 충돌 −1, 없음 0)의 평균, `proximity` = 1 − 2·|점수차|/10, `M = 0.5·explicit + 0.5·proximity`, [−1, 1]로 자름.
7. **CIO 종합**(기본 opus, 실패 시 sonnet 대체 기록): 머릿수가 아니라 근거의 질. 합의는 지지자 4명 이상이고, 각 지지자가 (a) 다른 지지자 1명 이상에게 R3 공감을 표명했고 (b) 다른 지지자 과반에게 R3 충돌을 표명하지 않았어야 코드 검증을 통과한다(규칙 변경 경위: DECISIONS D-012).

## 자산군 시각과 채점

- **범위**: 투자 판단을 돕는 일반적 시각만 낸다. 종목·ETF·티커, 매수/매도 지시, 매매 타이밍, 레버리지, 구체적 비중(%), 수익 보장, 본인 사칭 표현은 `validate.guardrail_problems`가 찾아 재생성시킨다.
- **대상**: `config/assets.yaml`의 자산군 5개(미국 주식, 미국 장기 국채, 단기채·현금, 하이일드 신용, 달러) × 고정 기간 2개(단기 1~4주, 중기 3~12개월). 기간은 위원이 고르지 않는다(같은 막대에 다른 기간이 섞이지 않게).
- **에이전트 출력**: R1·R3의 `asset_views` 10개. 각 항목은 확대/중립/축소/기권, 확신도, 근거 1~2문장, 근거 앵커, 반증 조건. 기권이 아니면 근거 앵커와 반증 조건 필수, 자산군×기간마다 정확히 1개(`validate.asset_view_problems`).
- **분포(코드)**: `stats.asset_distribution` — 판단한 위원만 비율로 집계, 기권은 따로. 판단 위원이 3명 미만이면 분포를 그리지 않고 다수 시각도 정하지 않는다.
- **CIO**: `asset_calls` 10개(확대/중립/축소/판단 보류) + 시각을 바꿀 기계 판독형 trigger. 다수 시각과 다르면 `majority_note_ko` 필수, trigger의 new_view는 현재 시각과 달라야 한다(`validate.asset_call_problems`).
- **채점**(`scoring.py`): 판단일 D, 기간 4주/12주. 채점 지표의 D 이전 마지막 관측값과 만기일 이전 마지막 관측값(만기 4일 이내)으로 변화를 계산한다. 미국 주식·달러는 변화율(%), 장기 국채·하이일드는 금리·스프레드 변화를 부호 반전(bp, 하락 = 보유자 우호), 단기채·현금은 2년물 이자(기간 비례) − S&P 500 변화율(%p). 중립 구간을 넘으면 확대·축소, 아니면 중립. 판단과 같으면 적중. 채점일 이후의 데이터는 쓰지 않는다(재실행·소급 시 미래 데이터 누수 방지).
- **비교 기준**: 위원회(CIO) 판단 자리마다 "항상 중립", "항상 확대", "직전 같은 기간 추세 추종"의 적중을 함께 계산한다. 표본 26회 미만이면 "참고용".
- **토론 전후 비교**(`scoring.round_pairs`, `round_summary`): 같은 위원·회차·자산군·기간의 R1과 R3를 짝지어 `scorecard.json`에 저장된 실제 결과로 채점한다. 두 라운드 모두 판단한 자리만 센다. 사이트를 만들 때 계산하고 저장하지 않는다. 채점된 바뀐 판단이 26건 미만이면 "참고용". 토론 없는 비교 집단이 없어 인과로 해석하지 않는다.
- **저장**: 회차별 `scorecard.json`, SQLite `asset_views`, `asset_calls`, `outcomes`(스키마 v2, v1에서 자동 이전).
- **표기**: 에이전트는 "○○ 에이전트" + 프레임워크 한 줄로 표기하고, 실제 인물 이름은 "근거: ○○ 공개 저작"에만 쓴다. 프롬프트는 3인칭 서술을 요구하고 본인 사칭 표현은 가드레일이 잡는다.

## 검증

- **숫자 대조**(`src/council/validate.py`): `_ko`로 끝나는 모든 서술 필드에서 숫자 토큰 추출(%, %p, bp, 천 단위 구분, 만·천·억 정규화, 부호). 허용:
  - (a) 앵커 값: 토큰의 자릿수 기준 반올림 일치, 단 표시 자릿수보다 한 자리 덜까지만(예: 4.85 → 4.9 허용, 5 불허). 절댓값, 단위 환산(bp↔%p, 천 명↔명) 포함. 단위 종류(%·bp·건수)가 맞아야 한다.
  - (b) 코드 파생값: 앵커 비고에 코드가 적은 수치(52주 고점 등), 코드가 계산한 위원회 통계(CIO만).
  - (c) 화이트리스트: 연도, 날짜, 점수 −5~+5, 기간(1~4주, 3~12개월, 52주 등), 순번, 만기(10년물), 정책 상수(물가 목표 2%, 25/50/75bp).
  - (d) 같은 회차가 선언한 반증 조건·관전 포인트의 임계값.
  - 그 밖의 숫자 → 위반 목록을 붙여 최대 2회 재생성 → 남으면 그 문장을 앵커 값으로 만든 문장으로 바꾸고 `run_meta.json`의 `replacements`에 남긴다.
- **구조 검증**: anchor_id 실재, R2 상대·claim_id, R3 공감/충돌 중복·자기 자신, CIO 합의·충돌 규칙. 위반 시 같은 재생성 루프.
- **스키마**: 모든 LLM 출력은 pydantic v2 모델(`src/council/schemas.py`). `claude -p --json-schema`의 `structured_output`을 우선 쓰고, 없으면 텍스트에서 JSON을 추출. 스키마 위반은 최대 3회 시도.
- **한계**: 숫자 대조는 값 기준이라 우연히 다른 앵커와 같은 값은 통과할 수 있다. 지표 의미까지 대조하지는 않는다.

## 저장

- `data/runs/YYYY-MM-DD/`: `anchors, charts, calendar, brief, r1, r2, r3, cio, stats, falsifier_check, scenario_check, scorecard, usage, run_meta` JSON.
- `data/council.sqlite`: `runs, anchors, scores, falsifiers, usage` + `schema_version`.
- mock 결과는 `data/runs_mock/`, `data/council_mock.sqlite`(gitignore)에만 저장한다.

## 화면

- 회차 페이지(`runs/<날짜>/index.html`)는 결론, 직전 회차와 달라진 시각, 자산군 5개 시각, 다음에 볼 조건 3개 순서다. 위원별 판단과 토론 전문은 `runs/<날짜>/debate.html`에 있다(D-033).
- 반증 점검은 충족된 조건과 임계값에 가까운 조건만 먼저 보인다. 가까움의 기준은 `config/moves.yaml`의 `near`다.
