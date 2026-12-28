# US Market Council — Claude Code 빌드 지시문 (v1)

> 사용자는 이 파일을 실행하기 전에 별도의 준비를 마쳤다: GitHub 권한 갱신, 구독 토큰 발급과 macOS 키체인 저장(서비스명 `us-market-council-claude-oauth`), 프로젝트 `.claude/settings.local.json` 허용 목록 작성.
> 이 세션은 Claude 데스크톱 앱의 Code 탭(로컬)에서 실행될 수 있다. 그 경우 터미널 환경변수가 없을 수 있다.
> 너는 그 준비를 직접 수행하지 않는다. 0단계에서 완료 여부만 검증한다.

### B0. 역할과 최우선 규칙

너는 이 프로젝트의 단독 엔지니어다. 목표는 **실제로 동작하는 결과물**과 **공개된 웹 대시보드**를 사람의 추가 입력 없이 완성하는 것이다.

절대 규칙 (위반하면 작업 실패로 간주한다):

1. **자율 진행**: 0단계의 일괄 질문 1회 이후에는 사용자에게 질문하지 않는다. 막히면 (a) 원인 분석 → (b) 다른 방법으로 최대 3회 재시도 → (c) 아래 기본값/대안으로 진행 → (d) `docs/DECISIONS.md`에 기록하고 계속한다. "어떻게 할까요?"로 멈추지 않는다.
2. **생략 금지**: 스텁, 가짜 구현, `TODO`, `FIXME`, `NotImplementedError`, `pass  # later`, placeholder 텍스트, lorem ipsum, 하드코딩된 가짜 시장 데이터(테스트 fixture 제외)를 남기지 않는다. "나중에", "간단히 하기 위해 생략"은 금지다.
3. **증거 없이 완료 선언 금지**: 모든 요구사항(REQ)은 테스트 이름, 명령 출력, 파일 경로 같은 증거가 있어야 ✅다. 증거가 없으면 ❌로 보고한다.
4. **격리**: 현재 작업 디렉터리 밖의 파일은 만들거나 고치지 않는다. 예외는 GitHub 새 리포와 그 리포의 Secret/Pages/Actions 설정뿐이다. 기존 리포(특히 `dart-radar`), 전역 git 설정, 전역 Python 패키지, 셸 설정 파일(~/.zshrc 등)은 건드리지 않는다. Python 의존성은 프로젝트 안의 `.venv`에만 설치한다.
5. **비밀 보호**: `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_API_KEY`, `FRED_API_KEY`의 값은 출력·로그·파일·커밋 어디에도 남기지 않는다. 존재 여부만 확인한다(환경변수는 `test -n "$VAR"`, 키체인은 `security find-generic-password -s us-market-council-claude-oauth >/dev/null 2>&1 && echo found`). 토큰 값은 파이프로만 다른 명령에 넘긴다. push 전에 반드시 유출 스캔을 한다(B7-4).
6. **진행 기록**: `PROGRESS.md`에 단계별 상태(시작·완료·증거·남은 일)를 계속 갱신한다. 대화 맥락이 압축되거나 세션이 끊기면 `PROGRESS.md`와 `docs/DECISIONS.md`를 먼저 읽고 이어서 진행한다.
7. **작업 목록**: 시작 시 B9의 10개 단계를 할 일 목록 도구(Task/Todo)에 등록하고, 단계마다 상태를 갱신한다.
8. **사실 확인**: CLI 플래그, GitHub Action 버전, 설치 방법처럼 바뀔 수 있는 것은 기억에 의존하지 말고 실행(`--help`)이나 공식 문서(WebFetch)로 확인한 뒤 쓴다. 확인 결과는 `docs/DECISIONS.md`에 남긴다.
9. **언어**: 대시보드, README, 보고서는 한국어로 쓴다. 코드, 식별자, 커밋 메시지는 영어로 쓴다.

---

### B1. 무엇을 만드는가

**US Market Council**: 실존 투자자 7인이 **공개한 글에 근거한 투자 프레임워크**를 적용하는 AI 에이전트 7개가, 미국 시장의 같은 거시 데이터를 놓고 3라운드 토론을 한다. 그 뒤 CIO 에이전트가 합의점과 충돌점을 종합해 결론을 낸다. 결과는 매주 공개 웹 대시보드로 발행한다.

기존 시제품(Gemini로 만든 대시보드)에는 세 가지 결함이 있었다. 이번 시스템은 이를 구조적으로 막아야 한다.
- (a) 숫자 오류: 2025년 3분기 GDP 4.3%를 2026년 3분기 수치로 표기했다. (정정: 4.3%는 2026-11-25 2차 추정치로 3.4%에서 올라간 값이라 맞는 숫자였다.)
- (b) 오래된 데이터: 10년물을 4.9%로 표기했지만 당시 실제는 5%를 넘었다.
- (c) 페르소나가 실제 저작에 근거하지 않았고, 인용문을 지어냈다.

7인 (UI 표기 순서는 1라운드 점수순으로 동적 정렬한다):

| id | 한글명 | 영문명 | 핵심 렌즈 |
|---|---|---|---|
| `yardeni` | 에드 야데니 | Ed Yardeni | 성장·기업이익(EPS)·생산성 |
| `sonders` | 리즈 앤 손더스 | Liz Ann Sonders | 실물 체력·고용/소비·시장 내부 확산도(breadth) |
| `mauboussin` | 마이클 모부신 | Michael Mauboussin | 기대치 투자·ROIC·가치평가 |
| `elerian` | 모하메드 엘 에리언 | Mohamed El-Erian | 통화정책·국채금리·글로벌 거시 |
| `marks` | 하워드 막스 | Howard Marks | 신용 사이클·투자심리·하방위험 |
| `dalio` | 레이 달리오 | Ray Dalio | 부채 사이클·통화·지정학 구조 |
| `grantham` | 제러미 그랜섬 | Jeremy Grantham | 장기 밸류에이션·평균회귀·거품 |

---

### B2. 확정된 설정값 (0단계 답변으로 덮어쓸 수 있음)

| 항목 | 기본값 |
|---|---|
| 프로젝트 루트 | 현재 작업 디렉터리 (`~/프로젝트/us-market-council`) |
| GitHub 리포 | `<gh 로그인 계정>/us-market-council`, **public**. 이름이 이미 있으면 `-2`, `-3` 접미사 |
| 공개 범위 | GitHub Pages 공개 사이트 |
| 정기 실행 | 매주 토요일 08:17 KST = 금요일 23:17 UTC (`17 23 * * 5`) + 수동 실행(`workflow_dispatch`) |
| LLM 인증 | 1순위 Claude 구독(`claude -p` + `CLAUDE_CODE_OAUTH_TOKEN`), 대안 `ANTHROPIC_API_KEY`(Anthropic SDK), 테스트용 `mock` |
| 모델 | 에이전트·맥락 브리프: `sonnet` / CIO 종합: `opus`. 별칭을 쓰고 `config/settings.yaml`에서 변경 가능. opus 호출이 실패하면 sonnet으로 대체하고 기록 |
| Python | 3.11 이상, `.venv` |
| 라이선스 | 코드 MIT. 생성 콘텐츠에는 "투자 조언 아님" 면책 |

---

### B3. 요구사항 표 (REQ) — 모두 증거가 있어야 완료

`docs/REQUIREMENTS.md`와 `config/requirements.yaml`(REQ별로 검증 테스트의 pytest node id 또는 검증 명령을 매핑)로 만든다. `scripts/check_requirements.py`가 이 매핑을 실행해서 결과표를 출력한다.

| ID | 요구사항 | 최소 검증 방법 |
|---|---|---|
| REQ-01 | 새 디렉터리와 새 리포만 사용. 기존 리포, 전역 설정, 디렉터리 밖 파일은 변경 없음 | 리포 생성 로그, `git config --global --list` 전후 비교 기록 |
| REQ-02 | 미국 거시·시장 지표를 **키 없이** FRED에서 수집. 지표마다 값, 단위, 관측일, 수집 시각(UTC), 출처 URL, 신선도 상태를 저장 | 수집기 단위 테스트(기록된 실제 CSV fixture), 라이브 수집 1회 로그 |
| REQ-03 | 에이전트와 CIO 서술 속 데이터 숫자가 전부 앵커 표와 일치. 불일치하면 재생성, 그래도 실패하면 표시 | 음성 테스트: 지어낸 숫자가 든 fixture를 검증기가 반드시 잡아야 함 |
| REQ-04 | 7인 페르소나 카드: 1인당 공개 1차 출처 URL 5개 이상, 그중 2025~2026년 자료 2개 이상, 최근 공개 입장(날짜·출처), 직접 인용 규칙 준수 | 카드 스키마 테스트, 출처 개수·연도 검사 |
| REQ-05 | 페르소나 충실도 테스트: 1인당 공개 저작으로 답을 확인할 수 있는 질문 3개 이상, LLM 판정 통과율 기록 | 라이브 실행 결과 `reports/fidelity_*.json` |
| REQ-06 | 토론 프로토콜: R1 블라인드 → R2 짝지은 반박 → R3 수정 → CIO 종합 | 엔진 테스트(mock), 라이브 산출물의 라운드별 JSON |
| REQ-07 | 평균, 중앙값, 표준편차, 범위, R1→R3 변화, 7×7 동의 행렬, 합의 지지자 수 검증은 **코드가 계산** (LLM이 계산하지 않음) | 통계 단위 테스트 |
| REQ-08 | 반증 조건을 기계가 읽을 수 있게(지표 id + 비교 연산자 + 임계값) 저장하고, 다음 회차에 자동 점검 | 점검 로직 단위 테스트 |
| REQ-09 | 맥락 브리프: 최근 7~14일 주요 사건 목록. 사건마다 날짜와 출처 URL 필수. 실패해도 파이프라인은 계속 진행하고 배너로 표시 | 스키마 테스트, 실패 주입 테스트 |
| REQ-10 | LLM 백엔드 3종(`claude_cli` 기본, `anthropic_api`, `mock`)을 설정 한 줄로 교체 | 백엔드별 테스트(cli·api는 계약 테스트, mock은 E2E) |
| REQ-11 | 대시보드: B6의 3탭 구조와 추가 섹션, 아카이브, 방법론·면책 페이지, 한국어, 모바일 폭 대응 | HTML 구조 테스트, 스크린샷 또는 렌더 검사 |
| REQ-12 | 회차별 JSON 아카이브(`data/runs/YYYY-MM-DD/`) + SQLite 기록(앵커·점수·반증조건·사용량) | 저장·재로딩 테스트 |
| REQ-13 | GitHub Actions 주간·수동 실행, Pages 배포, 공개 URL이 HTTP 200이고 최신 회차 날짜를 포함 | `gh run` 결과, `curl` 검사 로그 |
| REQ-14 | 비밀값 노출 없음 (코드, 로그, 커밋 이력, 사이트) | 유출 스캔 스크립트 결과 |
| REQ-15 | `make verify` 전체 통과, 스텁·TODO 없음 | `make verify` 출력 |
| REQ-16 | 로컬 라이브 1회와 Actions 라이브 1회 성공 | 산출물 경로, 실행 URL |
| REQ-17 | 호출별 토큰·추정 비용·소요시간을 기록하고 대시보드 하단에 표시 | 사용량 테이블 테스트 |
| REQ-18 | 문서: README(외부 독자용), docs/RUNBOOK.md(운영·장애 대응·토큰 재발급), docs/METHODOLOGY.md, docs/DECISIONS.md, REPORT.md | 파일 존재와 필수 섹션 검사 |
| REQ-19 | 장애 대응: 재시도·백오프, 부분 결과 발행(배너), 실패 시 Actions 잡 상태가 실패로 표시 | 실패 주입 테스트 |
| REQ-20 | 0단계 이후 사용자 질문 0회 | `PROGRESS.md`에 자기 신고, 대화 로그 |

---

### B4. 아키텍처

```
us-market-council/
├── BUILD_PROMPT.md            # 이 파일 (커밋에 포함)
├── README.md  REPORT.md  PROGRESS.md  LICENSE  Makefile  pyproject.toml  .gitignore
├── config/
│   ├── settings.yaml          # backend, models, schedule, thresholds, retries
│   ├── indicators.yaml        # FRED 시리즈 정의 (B5-1)
│   └── requirements.yaml      # REQ → 검증 매핑
├── personas/
│   ├── schema.json
│   ├── yardeni.yaml ... grantham.yaml
│   └── fidelity/<id>.yaml     # 충실도 질문 세트
├── src/council/
│   ├── data/fred.py           # 수집·파싱·신선도
│   ├── data/anchors.py        # 앵커 표 생성(파생 지표 계산 포함)
│   ├── context/brief.py       # 맥락 브리프(웹 검색)
│   ├── llm/base.py  llm/claude_cli.py  llm/anthropic_api.py  llm/mock.py
│   ├── prompts/               # 라운드별 프롬프트 템플릿 (.md, Jinja2)
│   ├── schemas.py             # pydantic v2 모델 (모든 LLM 출력)
│   ├── debate.py              # R1/R2/R3/CIO 오케스트레이션
│   ├── validate.py            # 숫자 대조 검증기, 인용 규칙 검사
│   ├── stats.py               # 집계·행렬·드리프트
│   ├── falsifiers.py          # 반증 조건 점검
│   ├── store.py               # SQLite + JSON 아카이브
│   ├── fidelity.py            # 페르소나 충실도 테스트
│   ├── site/build.py  site/templates/*.html.j2  site/static/{app.js,style.css}
│   └── cli.py                 # python -m council <command>
├── scripts/check_requirements.py  scripts/leak_scan.py  scripts/check_no_stubs.py
├── tests/ (unit, e2e, fixtures/)
├── data/  (runs/, council.sqlite)   # 회차 결과는 커밋으로 누적
├── site_dist/  (.gitignore, Actions에서 생성)
└── .github/workflows/weekly.yml
```

CLI 명령(모두 `python -m council ...`):
`fetch` · `brief` · `debate` · `site` · `run --backend {claude_cli|anthropic_api|mock|data_only} [--date YYYY-MM-DD]` · `fidelity` · `doctor`(환경·인증 점검).

Makefile 타깃: `setup` `test` `run-mock` `run-live` `site` `serve` `fidelity` `verify` `doctor`.

`make verify` 실행 순서 (하나라도 실패하면 non-zero 종료):
1. `pytest -q` (unit + mock E2E)
2. `scripts/check_no_stubs.py` — `src/`, `scripts/`, `site/`에서 금지 패턴 검색
3. `python -m council run --backend mock` → 스키마 검증 + 숫자 검증 통과 확인
4. `python -m council site` → HTML 구조 검사(B6 필수 요소 존재)
5. `scripts/leak_scan.py` — 작업 트리와 `git log -p`에서 `sk-ant-`, `oat01`, 환경변수 값 패턴 검색
6. `scripts/check_requirements.py` — REQ 표 출력(로컬에서 검증할 수 없는 REQ-13·16은 `pending-remote`로 표시)

---

### B5. 구성요소 사양

#### B5-1. 데이터 계층 (숫자는 코드만 만든다)

- 소스: `https://fred.stlouisfed.org/graph/fredgraph.csv?id=<SERIES>` (키 불필요).
  - 헤더가 `observation_date` 또는 `DATE`일 수 있으니 둘 다 처리한다.
  - 결측값은 `.` 또는 빈칸이다. 둘 다 처리한다.
  - User-Agent를 명시하고, 타임아웃과 지수 백오프로 3회 재시도한다.
  - `FRED_API_KEY` 환경변수가 있으면 공식 API를 대안 경로로 쓴다(선택). GitHub Actions 러너에서 CSV 엔드포인트가 차단되거나 실패하면, 그 사실과 무료 FRED API 키를 발급해 `FRED_API_KEY` Secret으로 등록하는 절차를 RUNBOOK과 REPORT에 적는다.
  - `site` 명령과 사이트 템플릿은 `run_meta.json`의 백엔드가 `mock`이면 "테스트 데이터" 워터마크를 크게 표시한다. 워크플로는 `mock` 결과를 배포하지 않는다(B7-2).
- 기본 시리즈 (`config/indicators.yaml`). 0~1단계에서 각 ID가 실제로 응답하는지 확인하고, 응답하지 않는 ID는 대체하거나 제외한 뒤 기록한다.

| key | FRED ID | 표시 | 파생 계산 |
|---|---|---|---|
| gdp_real_saar | A191RL1Q225SBEA | 실질 GDP 성장률(연율, 전기비) | 최신 분기 + 직전 분기 |
| cpi | CPIAUCSL | CPI | 전월비 %, 전년비 % (기준월 결측 시 "산출 불가"로 표시. 2025년 10월 데이터 공백이 있음) |
| core_cpi | CPILFESL | 근원 CPI | 전월비, 전년비 |
| core_pce | PCEPILFE | 근원 PCE | 전년비 |
| unrate | UNRATE | 실업률 | 최신, 전월 대비 |
| payrolls | PAYEMS | 비농업 고용 | 전월 대비 증감(천 명) |
| claims | ICSA | 신규 실업수당 청구 | 최신 주, 4주 평균 |
| fed_upper / fed_lower | DFEDTARU / DFEDTARL | 기준금리 범위 | 최근 변경일 |
| ust2y / ust10y / ust30y | DGS2 / DGS10 / DGS30 | 국채금리 | 최신, 1주·4주 변화(bp) |
| curve_10y2y | T10Y2Y | 장단기차 | |
| real10y | DFII10 | 10년 실질금리 | |
| breakeven10y | T10YIE | 10년 기대인플레 | |
| hy_oas | BAMLH0A0HYM2 | 하이일드 스프레드 | |
| vix | VIXCLS | VIX | |
| wti | DCOILWTICO | WTI | 1주·4주 변화 % |
| usd_broad | DTWEXBGS | 달러 지수(광의) | |
| sp500 | SP500 | S&P 500 | 1주·4주·52주 고점 대비 % |
| nasdaq | NASDAQCOM | 나스닥 종합 | 1주·4주 % |
| sentiment | UMCSENT | 미시간 소비자심리 | |

- 앵커 표 형식: `anchor_id`, `label_ko`, `value`, `unit`, `display`(표시 문자열, 반올림 규칙 포함), `obs_date`, `fetched_at_utc`, `source_url`, `freshness`(`fresh`/`stale`. 주기별 허용 지연: 일간 5영업일, 주간 14일, 월간 45일, 분기 120일).
- 무료 공식 소스가 없는 지표(선행 PER, EPS 추정치 등)는 **넣지 않는다**. 대시보드 "데이터 한계" 칸에 빠졌다고 명시한다.
- 테스트용 fixture는 실제 FRED 응답을 내려받아 `tests/fixtures/fred/`에 저장해서 쓴다(합성 금지).

#### B5-2. 페르소나 카드 (공개 저작 기반)

3~4단계에서 WebSearch/WebFetch로 **사람마다** 조사해서 `personas/<id>.yaml`을 만든다.

- 1차 출처를 우선한다(본인 글, 본인 소속 기관의 공식 페이지, 본인 저서 소개, 본인이 출연한 인터뷰 원문). 출처 예시:
  - Marks: oaktreecapital.com 메모
  - Grantham: gmo.com 리서치·서한
  - Mauboussin: Morgan Stanley Counterpoint Global 리포트
  - Dalio: 저서, 본인 공식 채널, 기고문
  - El-Erian: 본인 칼럼(Project Syndicate, FT, Bloomberg Opinion 등 접근 가능한 것)
  - Sonders: Schwab 공식 코멘터리
  - Yardeni: Yardeni Research 공개 글
- **현재 소속과 활동 여부를 확인**해서 카드에 적는다(`affiliation_checked_on`).
- 유료벽 너머의 자료는 쓰지 않는다. 접근 가능한 요약이나 공개본만 쓴다.
- 카드 스키마(`personas/schema.json`) 필수 필드:
  - `id, name_ko, name_en, affiliation, affiliation_checked_on, lens`
  - `core_beliefs` (5~8개, 각 항목에 `source_ids`)
  - `indicators_watched` (B5-1 `anchor_id`에 매핑. 매핑이 없으면 `unmapped`로 표시)
  - `decision_rules` (조건 → 판단 형태로 4~8개)
  - `known_biases` (2~4개, 공정하게)
  - `what_changes_mind` (2~4개)
  - `recent_public_stance` (2025~2026년, 날짜·요지·`source_ids`)
  - `scoring_tendency` (−5~+5 중 평소 위치와 그 근거)
  - `voice_notes` (어조 특징. 문체 흉내 수준까지만)
  - `sources`: `[{id, title, url, date, type}]` — 5개 이상, 2025~2026년 자료 2개 이상
  - `last_reviewed`
- **인용 규칙**: 카드와 출력물 모두 원문 직접 인용은 출처당 1회, 15단어(한국어 번역 시 비슷한 길이) 미만. 나머지는 전부 의역한다. 지어낸 인용은 금지다. 출력물에 큰따옴표 인용이 있으면 검증기가 해당 카드 `sources`의 인용 목록에 있는지 확인한다. 없으면 따옴표를 제거하고 "~의 관점에서"처럼 서술로 바꾼다.
- 대시보드 표기: 에이전트 이름 옆에 "공개 저작 기반 프레임워크 적용 · 본인 견해 아님" 문구를 단다. 실존 인물의 사진·로고는 쓰지 않는다(이니셜 아바타 사용).
- 충실도 질문 세트 `personas/fidelity/<id>.yaml`: 1인당 질문 3개 이상. 질문마다 `expected_position`(공개 저작에 근거한 요지)과 `source_ids`를 둔다. 판정은 LLM 판정자가 `consistent`/`partially`/`inconsistent` 중 하나로 한다. 통과 기준: 1인당 `inconsistent` 0개이고 `consistent` 2개 이상. 실패한 사람은 카드를 1회 보강한 뒤 다시 테스트하고, 결과를 모두 기록한다.

#### B5-3. 맥락 브리프 (REQ-09)

- `claude -p` 1회 호출. 이 호출에만 `WebSearch`, `WebFetch` 도구를 허용한다. 조사 범위는 실행일 기준 최근 7~14일의 미국 시장 관련 주요 사건(연준, 물가·고용 발표, 재정·정치, 지정학, 에너지, 주요 기업 실적, AI 투자)이다.
- 출력 스키마: `events: [{date, title_ko, summary_ko(2문장 이내, 의역), category, source_url, source_name}]` 5~12개 + `as_of`.
- `source_url`이 없는 사건은 버린다.
- 에이전트에게 전달할 때 **브리프 속 숫자는 앵커로 쓰지 못한다**고 명시한다. 숫자 근거는 앵커 표만 쓴다.
- 실패하면 브리프 없이 진행하고 대시보드에 배너를 띄운다.

#### B5-4. LLM 백엔드 (REQ-10)

공통 인터페이스: `complete(system: str, user: str, schema: type[BaseModel], model: str, tools: list[str]|None) -> (parsed, usage)`.

**`claude_cli` (기본)**:
- `subprocess`로 `claude -p` 호출. **`--bare`는 쓰지 않는다**(bare 모드는 구독 OAuth를 읽지 않는다).
- 작업 디렉터리는 매번 빈 임시 디렉터리로 해서 프로젝트 CLAUDE.md와 설정이 끼어들지 않게 한다.
- 기본 플래그 후보: `--output-format json`, `--model <alias>`, `--system-prompt <페르소나 시스템 프롬프트>`, `--tools ""`(맥락 브리프만 예외), `--disallowedTools "mcp__*"`, `--no-session-persistence`, `--max-turns`(필요 시).
- 구조화 출력은 `--json-schema`를 우선 시도하고 응답의 `structured_output` 필드를 읽는다. 1단계 스파이크에서 `--tools ""`와 `--json-schema`가 함께 동작하는지 **실제로 실행해 확인**한다. 동작하지 않으면 "JSON만 출력하라"는 지시 + `result` 텍스트에서 JSON 추출 + pydantic 검증 + 최대 2회 재시도 방식으로 전환하고 기록한다.
- 사용량은 응답 JSON의 `usage`, `total_cost_usd`(클라이언트 추정치), 소요시간을 기록한다.
- 인증: GitHub Actions에서는 Secret으로 주입된 `CLAUDE_CODE_OAUTH_TOKEN`을 쓴다. 로컬에서는 환경변수가 있으면 그것을, 없으면 `claude` CLI의 기존 로그인을 쓴다(키체인 토큰을 subprocess 환경에 주입하는 옵션도 구현하되, 로그에 남기지 않는다). 인증 실패(`authentication_failed` 등)는 즉시 명확한 오류로 중단하고 재시도하지 않는다. `rate_limit`·`overloaded`는 백오프로 재시도한다.

**`anthropic_api`**: 공식 Python SDK, `ANTHROPIC_API_KEY`. 같은 인터페이스. 키가 없으면 계약 테스트만 수행한다.

**`mock`**: 결정적 출력. **앵커 표에서 실제 값을 읽어** 스키마에 맞는 응답을 만든다. 그래야 검증기를 통과한다. 별도로 "지어낸 숫자 포함" 불량 fixture를 둬서 검증기가 잡아내는지 음성 테스트한다.

#### B5-5. 토론 프로토콜 (REQ-06, 07, 08)

점수 척도는 −5(강한 경계·방어) ~ +5(강한 낙관·성장)이다. `config/settings.yaml`에 앵커 설명을 둔다: −5 / −3 / −1 / 0 / +1 / +3 / +5 각 단계의 의미.

**R1 (블라인드)**: 에이전트 7개가 병렬로 분석한다(동시 실행 수 설정 가능, 기본 3). 입력은 앵커 표, 맥락 브리프, 자기 카드, 직전 회차의 자기 결론(있으면), **다른 에이전트 출력은 넣지 않는다**. 출력 스키마:
- `score`(정수 −5~+5), `stance_label_ko`, `core_thesis_ko`(2~3문장)
- `evidence: [{anchor_id, interpretation_ko}]` (3~6개, `anchor_id` 필수)
- `key_risks_ko` (2~4개)
- `falsifiers: [{anchor_id, op(">"|"<"|">="|"<="), threshold, horizon_weeks, meaning_ko}]` (2~4개)
- `horizon_views: {short_1_4w_ko, mid_3_12m_ko}`
- `confidence`(0~1)
- `claims: [{claim_id, text_ko}]` (3~5개, R2 반박 대상)

**R2 (반박)**: R1 점수로 정렬해서 1↔7, 2↔6, 3↔5를 짝짓는다. 각자 상대의 `claims` 중 1~2개를 골라 반박한다. 4위(중앙값)는 양 끝 진영의 가장 약한 주장을 하나씩 반박한다. 출력: `rebuttals: [{target_agent, target_claim_id, argument_ko, evidence_anchor_ids}]`, `concessions_ko`(인정하는 점 0~2개).

**R3 (수정)**: 자기 R1과 자기에게 온 반박 전부를 받는다. 출력: `final_score`, `changed: bool`, `reason_ko`, R1과 같은 형식의 최종 `falsifiers`, `agrees_with`/`disagrees_with` (에이전트 id 목록, 각각 이유 1문장).

**집계 (코드, LLM 아님)**: 평균, 중앙값, 표준편차, 범위, R1→R3 이동량, 7×7 동의 행렬(`agrees_with`/`disagrees_with`와 점수 거리를 결합한 규칙을 문서화), 스탠스 라벨(평균 구간별 고정 규칙).

**CIO 종합 (opus)**: 입력은 앵커 표, 브리프, R1~R3 전체, 집계 결과. 규칙: 머릿수가 아니라 근거의 질로 판단할 것. 출력:
- `regime_label_ko`
- `consensus: [{title_ko, detail_ko, supporting_agents}]` (2~3개) — 코드가 검증한다. `supporting_agents`는 4명 이상이고, 그 에이전트들의 R3 `agrees_with`/근거와 모순되지 않아야 한다.
- `conflicts: [{axis_title_ko, side_a_agents, side_b_agents, detail_ko}]` (2~3개)
- `short_term`, `mid_term`: `{title_ko, detail_ko, tag_ko}`
- `watchlist: [{title_ko, anchor_id, op, threshold, why_ko}]` (3~5개, 기계 판독형)
- `what_would_change_view_ko`
- `one_line_summary_ko`

**반증 점검 (REQ-08)**: 회차가 시작될 때 직전 회차의 모든 `falsifiers`와 `watchlist`를 새 앵커 값과 비교한다(코드). 결과는 `triggered` / `not_triggered` / `no_data`로 나눠 대시보드 "지난주 반증 조건 점검" 섹션에 표시하고, 에이전트 R1 입력에도 넣는다.

**숫자 검증기 (REQ-03)**:
- 모든 LLM 서술 필드에서 숫자 토큰을 추출한다(%, bp, 소수, 천 단위 구분, 한국어 단위 "만 명" 등 정규화).
- 허용하는 숫자: (a) 앵커 값과 일치하는 것(표시 정밀도 기준 반올림 허용), (b) 앵커에서 기계적으로 파생된 값(변화폭 등. 검증기가 계산 가능한 것만), (c) 화이트리스트 — 연도, 날짜, 점수 −5~+5, 기간 표현(1~4주, 3~12개월), 순번.
- 그 밖의 숫자가 있으면 해당 호출을 위반 목록과 함께 재생성(최대 2회)한다. 그래도 남으면 해당 문장에 `⚠ 미검증 수치` 표시를 하고 실행 보고서에 기록한다.

#### B5-6. 저장 (REQ-12, 17)

- `data/runs/YYYY-MM-DD/`: `anchors.json`, `brief.json`, `r1.json`, `r2.json`, `r3.json`, `cio.json`, `stats.json`, `falsifier_check.json`, `usage.json`, `run_meta.json`(백엔드, 모델, 커밋 SHA, 시작·종료 시각, 경고 목록).
- `data/council.sqlite`: anchors, scores, falsifiers, usage 테이블. 스키마 버전 관리.
- Actions 실행 결과도 리포에 커밋해서 누적한다(봇 커밋, `[skip ci]`).
- `mock` 백엔드 결과는 `data/runs_mock/`과 `data/council_mock.sqlite`에만 저장한다(둘 다 `.gitignore`). 실제 아카이브와 섞이지 않게 하는 테스트를 둔다.

---

### B6. 대시보드 사양 (REQ-11)

정적 사이트(Jinja2 → HTML + 바닐라 JS + CSS, 외부 CDN 의존 최소화)를 만든다. 원본 Gemini 대시보드 구조를 따르고, 개선 사항을 더한다.

**공통 헤더**: 배지 "AI INVESTMENT COMMITTEE" · 기준 시점(실행일, KST) · 제목 "미국 시장 7인 AI 에이전트 주간 브리핑" · 부제 · 버튼 [요약 리포트 복사](마크다운 요약을 클립보드로) · 탭 3개.

**탭 1 — 전체 요약 대시보드**
1. **거시 데이터 앵커**: 카드 그리드. 카드마다 라벨, 값, 배지(규칙 기반: 예 `강세/확장`, `하방 경직`, `고금리 부담`), 보조 설명, 관측일, 신선도 표시, 출처 링크. 핵심 카드 6~8개를 보이고 "전체 지표 보기"로 펼친다.
2. **7인 시각 스펙트럼**: −5~+5 막대. 0 기준선, 색상 3분류(성장·수급 우호 / 선별·조건부 경계 / 밸류에이션·금리·구조 경계), 점수와 라벨, R1→R3 변화 화살표, 위원회 평균·중앙값·표준편차. 행을 클릭하면 아래 상세 패널이 바뀐다.
3. **에이전트 상세 패널**: 이름(한·영), 렌즈, 점수 배지, 핵심 시각, 주요 근거(앵커 링크), 주시 리스크, 반증 조건, 주요 공감·충돌 에이전트, 빠른 전환 버튼, "프레임워크 출처" 펼치기(카드 `sources` 링크).
4. **라운드 2 교차 검증**: 합의점(지지 에이전트 칩) · 충돌점(A vs B 칩).
5. **CIO 종합**: 현재 국면 라벨, 단기(1~4주)·중기(3~12개월) 카드, 핵심 관전 포인트(기계 판독형 트리거 + 현재 값 대비 거리), 견해를 바꿀 조건.
6. **지난주 반증 조건 점검** (첫 회차에는 "이전 회차 없음").
7. **이번 주 맥락 브리프** (사건 목록 + 출처 링크).
8. **데이터 한계와 경고 배너** (빠진 지표, 미검증 수치, 브리프 실패 등).

**탭 2 — 7인 에이전트 상세 비교**: 7개 에이전트의 R1·R2·R3를 나란히 본다(아코디언). 반박을 주고받은 내역과 점수 변경 사유.

**탭 3 — 의견 일치·충돌 매트릭스**: 7×7 동의 행렬 히트맵(코드 계산), 합의·충돌 축, CIO 종합 요약.

**추가 페이지**: `archive.html`(회차 목록과 평균 점수 추이 미니 차트), `methodology.html`(데이터 출처, 토론 프로토콜, 검증 방식, 페르소나 출처 전체 목록, 한계), 모든 페이지 하단에 면책 문구("투자 권유 아님 · 에이전트 출력은 공개 저작 기반 프레임워크를 적용한 AI 생성물이며 해당 인물의 실제 견해가 아님 · 데이터: FRED"), 사용량 요약, 생성 시각, 커밋 SHA.

**품질 기준**: 한국어 폰트 스택, 360px 폭에서 깨지지 않음, 색만으로 의미를 전달하지 않음(라벨 병기), 라이트 모드 기준. 가능하면 다크 모드 대응. HTML 검사 테스트는 필수 섹션 id가 모두 존재하는지와 빈 섹션이 없는지 확인한다. Playwright를 `.venv`에 설치할 수 있으면 360px·1280px 스크린샷을 `reports/screens/`에 저장해서 직접 확인한다. 설치할 수 없으면 기록하고 HTML 구조 검사로 대체한다.

---

### B7. GitHub 배포 (REQ-13, 14)

1. **리포 생성**: `gh api user --jq .login`으로 계정 확인 → `gh repo create <login>/<name> --public --source=. --remote=origin` (이름이 충돌하면 접미사).
2. **Secret 등록**: 키체인에 있으면 `security find-generic-password -s us-market-council-claude-oauth -w | gh secret set CLAUDE_CODE_OAUTH_TOKEN --repo <login>/<name>`, 환경변수에 있으면 `printf '%s' "$CLAUDE_CODE_OAUTH_TOKEN" | gh secret set CLAUDE_CODE_OAUTH_TOKEN --repo <login>/<name>`. 등록 후 `gh secret list --repo <login>/<name>`로 이름만 확인한다. 값은 절대 출력하지 않는다. 토큰이 없으면 이 단계를 건너뛴다. 이 경우 워크플로는 **데이터 전용 모드**(앵커 표, 반증 점검, "에이전트 미실행" 배너)로만 발행한다. mock 토론 결과는 공개 사이트에 절대 발행하지 않는다(가짜 분석이 공개되는 것을 막기 위함). 보고서에 명시한다.
3. **워크플로** `.github/workflows/weekly.yml`:
   - 트리거: `schedule: '17 23 * * 5'`, `workflow_dispatch`(입력: `backend` = `claude_cli`|`anthropic_api`|`data_only`, 기본 `claude_cli`. `mock`은 선택지에 넣지 않는다)
   - `permissions`: `contents: write`, `pages: write`, `id-token: write`. `concurrency` 그룹 설정.
   - 단계: checkout → setup-python → setup-node → **Claude Code 설치**(설치 방법은 공식 문서를 WebFetch로 확인 후 결정) → `pip install` → `python -m council doctor` → `python -m council run --backend ${backend}` → 결과 커밋·push → `python -m council site` → Pages 아티팩트 업로드 → 배포.
   - Action 버전(`actions/checkout`, `setup-python`, `configure-pages`, `upload-pages-artifact`, `deploy-pages`)은 최신 메이저 버전을 확인한 뒤 고정한다.
   - 실패 처리: LLM 단계가 실패하면 부분 결과로 사이트를 배포하고 배너를 띄운 뒤, 잡을 실패 상태로 종료한다. `$GITHUB_STEP_SUMMARY`에 요약을 쓴다.
4. **push 전 유출 스캔**: `scripts/leak_scan.py`를 통과해야 push한다. `.gitignore`에 `.venv/`, `site_dist/`, `.env*`, `*.log`, `.claude/settings.local.json`을 넣는다.
5. **Pages 활성화**: `gh api -X POST repos/<login>/<name>/pages -f build_type=workflow`. 이미 있으면 `PUT`으로 갱신한다.
6. **원격 검증**: `gh workflow run weekly.yml` → `gh run watch --exit-status` → 실패하면 로그(`gh run view --log-failed`)로 원인을 고치고 재실행한다(최대 3회). 성공하면 Pages URL을 `curl -sS -o /dev/null -w '%{http_code}'`로 확인한다(최대 5분간 30초 간격). 200이고 본문에 최신 회차 날짜가 있어야 통과다.

---

### B8. 검증 체계 요약

- **단위 테스트**: FRED 파서(두 헤더 형식, 결측값), 파생 계산, 신선도, 스키마, 숫자 검증기(양성·음성), 인용 규칙, 통계, 동의 행렬, 반증 점검, 저장·재로딩, 사이트 필수 요소.
- **E2E (mock)**: fetch(fixture) → brief(mock) → R1~R3 → CIO → 검증 → 저장 → 사이트까지 한 번에.
- **실패 주입**: 브리프 실패, 1개 에이전트 스키마 위반 반복, FRED 1개 시리즈 실패, 인증 실패 → 각각 기대 동작(배너, 부분 결과, 즉시 중단)을 확인.
- **라이브**: 로컬 `make run-live` 1회, `make fidelity` 1회, Actions 1회.
- **독립 감사**: 모든 단계가 끝난 뒤, 서브에이전트(Agent/Task 도구)에 이 파일의 B3 REQ 표와 리포 경로만 주고 "각 REQ의 증거를 직접 확인해 ✅/❌ 판정하라"고 지시한다. 감사 결과가 너의 판정과 다르면 원인을 고친 뒤 다시 감사한다.

---

### B9. 작업 단계와 통과 조건

각 단계는 통과 조건을 만족해야 다음으로 넘어간다. 실패하면 고치고 같은 단계를 다시 검증한다. 단계가 끝날 때마다 `PROGRESS.md`를 갱신하고 로컬 git에 커밋한다(push는 7단계 이후).

**0단계 — 사전 점검, 일괄 질문, 권한 확인**
1. 환경 점검(값은 출력하지 않음): `sw_vers`, `python3 --version`(3.11 이상), `git --version`, `gh --version`, `node --version`, `claude --version`, `gh auth status`(repo·workflow 스코프), 구독 토큰 존재 여부(환경변수 `CLAUDE_CODE_OAUTH_TOKEN` 또는 키체인 `us-market-council-claude-oauth`, 값은 출력 금지), 현재 디렉터리 내용(`BUILD_PROMPT.md`, `.claude/`, `.DS_Store` 외에 다른 파일이 있으면 `app/` 하위 폴더에 프로젝트를 만들고 기록).
   - **`claude` CLI 경로 확인**: 앱 세션에서는 PATH가 터미널과 다를 수 있다. `command -v claude`가 실패하면 `~/.local/bin/claude`, `/opt/homebrew/bin/claude`, `/usr/local/bin/claude`, `~/.claude/local/claude` 순으로 찾는다. 찾은 절대경로를 `config/settings.yaml`의 `claude_cli_path`에 저장하고, `claude_cli` 백엔드는 이 경로를 쓴다. `gh`, `python3`, `node`도 같은 방식으로 확인한다.
2. 사전 준비 중 빠진 것이 있으면 이 시점에 **한 번에 모아서** 알린다(예: "workflow 스코프 없음 → `gh auth refresh -s workflow` 실행 필요"). 사용자가 해결할 수 없는 상태여도 멈추지 않고, 해당 기능을 대안으로 바꿔 진행한다(B2, B7-2 참조).
3. **일괄 질문 1회** (AskUserQuestion 도구, 답이 없으면 기본값):
   - 리포 공개 여부 (기본 public)
   - 정기 실행 요일·시각 (기본 토 08:17 KST)
   - 맥락 브리프 사용 여부 (기본 사용)
   - CIO 모델 (기본 opus)
4. **권한 확인**: 이후에 쓸 종류의 명령을 무해한 형태로 한 번씩 실행해서 남은 권한 창을 지금 다 띄운다(예: `git status`, `gh repo list --limit 1`, `python3 -c 1`, `make --version`, `curl -sI https://fred.stlouisfed.org`, `npm --version`, `claude --version`, WebFetch 1회, WebSearch 1회).
5. 프로젝트 `.claude/settings.local.json`이 이미 있으면 내용을 보존하고 아래 허용 목록 중 빠진 항목만 추가한다(덮어쓰기 금지). 없으면 새로 만든다. gitignore 대상이다.

```json
{
  "permissions": {
    "allow": [
      "Read", "Edit", "Write", "WebFetch", "WebSearch",
      "Bash(git *)", "Bash(gh *)", "Bash(python3 *)", "Bash(python *)", "Bash(.venv/bin/*)",
      "Bash(pip *)", "Bash(make *)", "Bash(curl *)", "Bash(npm *)", "Bash(npx *)", "Bash(node *)",
      "Bash(claude *)", "Bash(mkdir *)", "Bash(ls *)", "Bash(cat *)", "Bash(grep *)", "Bash(find *)",
      "Bash(sed *)", "Bash(printf *)", "Bash(echo *)", "Bash(test *)", "Bash(cp *)", "Bash(mv *)",
      "Bash(touch *)", "Bash(wc *)", "Bash(head *)", "Bash(tail *)", "Bash(sort *)", "Bash(jq *)",
      "Bash(sqlite3 *)", "Bash(date *)", "Bash(which *)", "Bash(env *)", "Bash(sleep *)", "Bash(open *)",
      "Bash(command *)", "Bash(sw_vers *)", "Bash(security find-generic-password *)"
    ]
  }
}
```
- ✅ 통과: 점검 결과와 질문 답(또는 기본값)이 `PROGRESS.md`에 기록됨.

**1단계 — 기술 스파이크 (가정 검증)**
1. `claude --help`로 B5-4 플래그가 존재하는지 확인한다.
2. 빈 임시 디렉터리에서 `claude -p --output-format json --model sonnet --tools "" --system-prompt "..." "..."`를 실제로 호출한다 → 인증이 성공하고 `result`·`usage`가 나오는지 확인한다.
3. 같은 조건에 `--json-schema`를 추가해서 `structured_output`이 나오는지 확인한다. 결과에 따라 구조화 출력 방식을 확정한다.
4. `--model opus` 호출이 가능한지 확인한다.
5. 맥락 브리프용으로 `--allowedTools "WebSearch" "WebFetch"`(또는 `--tools "WebSearch,WebFetch"`) 조합이 `-p`에서 동작하는지 확인한다.
6. FRED CSV에서 B5-1의 시리즈를 모두 받아본다 → 응답하지 않는 ID를 처리한다.
- ✅ 통과: `docs/DECISIONS.md`에 각 확인 결과(명령, 성공 여부, 확정한 방식)가 기록됨. 스파이크 호출 로그에 비밀값이 없음.

**2단계 — 스캐폴드**: 디렉터리 구조, `pyproject.toml`, `.venv`, Makefile, `.gitignore`, LICENSE, `git init`, 빈 테스트 실행.
- ✅ 통과: `make setup && make test`가 성공함.

**3단계 — 데이터 계층**: B5-1 전부 구현 + 실제 응답 fixture + 단위 테스트 + 라이브 `python -m council fetch` 1회.
- ✅ 통과: 테스트 통과, 라이브 앵커 표에 모든 지표의 값·관측일·출처가 있음(제외한 지표는 사유 기록).

**4단계 — 페르소나 조사와 카드**: 7인 조사 → 카드 7개 + 충실도 질문 7세트 + 스키마 검증 테스트.
- ✅ 통과: 카드마다 출처 5개 이상(2025~2026년 2개 이상), 모든 `core_beliefs`에 `source_ids`가 있음, 인용 규칙 검사 통과, `affiliation_checked_on`이 기록됨.

**5단계 — LLM 백엔드, 토론 엔진, 검증기, 통계, 저장**: B5-3~B5-6 전부 구현 + 단위 테스트 + 실패 주입 테스트 + mock E2E.
- ✅ 통과: `pytest` 전체 통과, 음성 테스트에서 지어낸 숫자를 100% 잡음.

**6단계 — 사이트**: B6 전부 구현 + HTML 구조 테스트 + (가능하면) 스크린샷 확인.
- ✅ 통과: mock 결과로 만든 사이트에 필수 섹션이 모두 있고 비어 있지 않음. 360px 폭에서 가로 스크롤 없음.

**7단계 — 로컬 라이브 실행**: `make run-live`(claude_cli) → `make fidelity` → `make site` → `make verify`.
- 라이브 결과를 직접 읽고 점검한다: 숫자가 앵커와 맞는지, 7명의 시각이 카드와 일관되는지, 합의 검증이 통과했는지, 인용 규칙을 지켰는지.
- 문제가 있으면 프롬프트나 검증기를 고친 뒤 다시 실행한다(최대 3회).
- ✅ 통과: `make verify` 통과, `data/runs/<오늘>/`에 산출물이 모두 있음, 충실도 결과가 기록됨(기준 미달인 사람은 보강 1회 후 결과 기록).

**8단계 — GitHub 배포**: B7 전부.
- ✅ 통과: Actions 실행 성공, Pages URL이 200이고 최신 날짜를 포함함. 실패 시 원인과 시도 내역이 기록됨.

**9단계 — 문서와 최종 보고**: README(외부 독자용: 무엇인지, 읽는 법, 한계, 면책), RUNBOOK(수동 실행, 모델·일정 변경, 토큰 재발급과 `gh secret set` 갱신 절차, 장애별 대응, API 키 백엔드로 전환하는 법, 페르소나 카드 갱신 절차), METHODOLOGY, DECISIONS 정리 → B8 독립 감사 → `REPORT.md` 작성.
- ✅ 통과: 감사와 자체 판정이 일치함.

---

### B10. 최종 보고 형식 (`REPORT.md` + 대화창 출력)

1. **결과 링크**: 공개 대시보드 URL, 리포 URL, 마지막 Actions 실행 URL
2. **REQ 표**: REQ-01~20 각각 ✅/❌ + 증거(테스트 이름, 파일 경로, 명령 출력 요약). ❌가 있으면 원인과 남은 조치를 적는다. 하나라도 ❌이면 "완료"라고 쓰지 않는다.
3. **이번 회차 요약**: 위원회 평균·중앙값, 국면 라벨, 합의 2~3개, 충돌 2개, 한 줄 결론
4. **충실도 테스트 결과**: 사람별 통과 여부
5. **검증 통계**: 숫자 검증 위반 건수(재생성 전·후), 재시도 횟수, 사용량·추정 비용
6. **사용자가 할 일**: 없으면 "없음". 있으면 정확한 명령과 함께 적는다(예: 토큰 미설정 시 `gh secret set` 명령).
7. **자율 결정 목록**: `docs/DECISIONS.md`에서 기본값·대안으로 진행한 항목 요약
8. **알려진 한계**: 예 — 선행 PER 등 무료 소스 부재, 페르소나는 공개 저작 기반 근사치, 구독 사용 한도 공유, 정책 변경 시 API 키 백엔드로 전환 필요

이제 B9의 0단계부터 시작한다.
