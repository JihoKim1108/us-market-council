# PROGRESS

세션이 끊기면 이 파일과 `docs/DECISIONS.md`를 먼저 읽고 이어서 진행한다.

## 0단계 — 사전 점검 ✅ (2026-11-28)
- macOS 27.2.1, python3 3.14.2 (`/opt/homebrew/bin/python3`), python3.12 사용(`/opt/homebrew/bin/python3.12`, Actions와 동일 버전), git 2.50.1, gh 2.97.0, node v25.9.0, claude 2.1.332 (`/opt/homebrew/bin/claude`)
- gh: 계정 JihoKim1108, 스코프 repo·workflow 포함
- 토큰: 환경변수 `CLAUDE_CODE_OAUTH_TOKEN` 없음, 키체인 `us-market-council-claude-oauth` 있음(값 미출력). `ANTHROPIC_API_KEY`·`FRED_API_KEY` 없음
- 디렉터리: BUILD_PROMPT.md, .claude/ 만 존재 → 루트에 프로젝트 생성
- `.claude/settings.local.json` 이미 존재, 허용 목록 전 항목 포함 → 변경 없음
- 전역 git 설정 sha256(시작 시점): `aa3528f2e4cc8a3de9c9ef2d9dfd828ebc059c6f997fb260e841980bf283bf9f`
- 리포 이름 `JihoKim1108/us-market-council` 사용 가능
- 일괄 질문 답: public / 토 08:17 KST(`17 23 * * 5`) / 맥락 브리프 사용 / CIO opus (모두 기본값)
- 사용자 질문 횟수: 0단계 1회 (이후 0회 유지 목표, REQ-20)

## 1단계 — 기술 스파이크 ✅
- 증거: `docs/DECISIONS.md` D-001~D-006. 로컬 CLI 로그인 만료 → 키체인 토큰 subprocess 주입으로 성공. `--json-schema`+`--tools ""` 동작, opus 동작, WebSearch/WebFetch 동작. FRED 22개 시리즈 모두 200.

## 2단계 — 스캐폴드 ✅
- `make setup && make test` 성공 (1 passed). 커밋 1b4f565.

## 3단계 — 데이터 계층 ✅
- `src/council/data/fred.py`, `src/council/data/anchors.py`, `tests/unit/test_fred.py` (15 passed)
- 라이브 수집: `reports/live_fetch_2026-11-28.log` — 22/22 시리즈, 앵커 40개. 모든 앵커에 값·관측일·출처 URL·수집 시각 존재.
- 산출 불가 2개: `cpi_yoy`, `core_cpi_yoy` (기준월 2025-10 FRED 결측 — 지시문이 예고한 공백, 제외 아님)

## 4단계 — 페르소나 조사와 카드 ✅
- `personas/*.yaml` 7개, `personas/fidelity/*.yaml` 7개(각 3문항), `personas/schema.json`, `src/council/personas.py`
- 검증: `tests/unit/test_personas.py` 전부 통과 — 출처 5개 이상·2025~2026 자료 2개 이상·`source_ids` 참조 무결성·인용 15단어 미만·`affiliation_checked_on` 기록
- 출처 URL 상태 확인 결과: docs/DECISIONS.md D-009
