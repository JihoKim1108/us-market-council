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
- 라이브 수집: `reports/live_fetch_2026-11-28.txt` — 22/22 시리즈, 앵커 40개. 모든 앵커에 값·관측일·출처 URL·수집 시각 존재.
- 산출 불가 2개: `cpi_yoy`, `core_cpi_yoy` (기준월 2025-10 FRED 결측 — 지시문이 예고한 공백, 제외 아님)

## 4단계 — 페르소나 조사와 카드 ✅
- `personas/*.yaml` 7개, `personas/fidelity/*.yaml` 7개(각 3문항), `personas/schema.json`, `src/council/personas.py`
- 검증: `tests/unit/test_personas.py` 전부 통과 — 출처 5개 이상·2025~2026 자료 2개 이상·`source_ids` 참조 무결성·인용 15단어 미만·`affiliation_checked_on` 기록
- 출처 URL 상태 확인 결과: docs/DECISIONS.md D-009

## 5단계 — LLM 백엔드·토론 엔진·검증기·통계·저장 ✅
- `src/council/llm/{base,claude_cli,anthropic_api,mock}.py`, `debate.py`, `validate.py`, `stats.py`, `falsifiers.py`, `store.py`, `context/brief.py`, `fidelity.py`, `prompts/*.md`, `cli.py`
- 테스트: `tests/unit/*`, `tests/e2e/test_pipeline.py` (실패 주입: 브리프 실패·에이전트 스키마 위반 반복·FRED 시리즈 실패·인증 실패·일시 오류 재시도·CIO 모델 대체) 전부 통과
- 음성 테스트: `tests/fixtures/bad_outputs/r1_fabricated.json`의 지어낸 숫자 10개를 100% 검출(`test_fabricated_fixture_caught_100_percent`)

## 6단계 — 사이트 ✅
- `src/council/site/{build.py,templates/*.j2,static/*}`; `python -m council site --backend mock --check` → SITE CHECK OK
- Playwright(`.venv` 내부 설치, 브라우저 경로 `.venv/ms-playwright`) 스크린샷: `reports/screens/site_dist_mock_*` — 360px·1280px 모든 페이지·탭 가로 넘침 0px (`reports/screens/site_dist_mock_report.json`)

## 7단계 — 로컬 라이브 실행 ✅
- 라이브 1회차(`reports/live_run_1_2026-11-28.txt`): 7/7 에이전트, 숫자 잔여 위반 0. 문제 2건 발견 → 브리프 사건 3개(partial), CIO 합의 3건 코드 검증 실패(규칙이 실현 불가능했음) → D-011, D-012로 수정
- 라이브 2회차(`reports/live_run_2_2026-11-28.txt`): status ok. 다른 위원 이름 표기 불일치(샌더스/야르데니/마우보신) 발견 → 프롬프트에 위원 명단 고정
- 라이브 3회차(최종, `reports/live_run_3_2026-11-28.txt`, `data/runs/2026-11-28/`): status ok, 7/7, 숫자 위반 최초 0·잔여 0, 비등록 인용 제거 0, 합의 2건 코드 검증 통과, 브리프 6건, 호출 23회, 클라이언트 추정 비용 $1.53, 소요 5.9분. 이름 표기 전부 정식.
- 직접 점검: 서술 숫자(GDP 4.3%, 10년물 4.85%, 실업률 4.1%, 근원 PCE 3.3% 등)가 앵커 표와 일치. 7명 점수가 카드 경향 범위와 일관(야데니 +1, 손더스 0, 모부신·엘 에리언·막스 −1, 달리오·그랜섬 −3).
- 충실도(`reports/fidelity_2026-11-28_144933_initial.json`): 7/7 통과, consistent 비율 0.905 → 보강 불필요. (첫 시도는 `render()` 인자명 충돌 버그로 호출 전 중단 → 수정 + `tests/unit/test_fidelity.py` 추가)
- `make verify`: REQ-20 자기 신고 추가 후 재실행

## 사용자 질문 자기 신고 (REQ-20)
- 0단계 일괄 질문 1회(AskUserQuestion, 4문항 모두 기본값 선택). **0단계 이후 사용자 질문 0회.**

## 8단계 — GitHub 배포 ✅
- 리포: https://github.com/JihoKim1108/us-market-council (public, `reports/repo_create_2026-11-28.txt`)
- Secret `CLAUDE_CODE_OAUTH_TOKEN` 등록(키체인 → 파이프), Pages `build_type=workflow` 활성화
- Actions 1차(https://github.com/JihoKim1108/us-market-council/actions/runs/46156817686): 실패 — (1) 그랜섬 R1에서 CLI `error_max_structured_output_retries` → partial, (2) 같은 잡 안에서 deploy-pages가 막 올린 아티팩트를 못 찾음. 잡은 의도대로 실패 상태로 표시됨(REQ-19 실증).
- 수정: CLI 구조화 출력 소진을 자체 스키마 재시도로 넘김(+테스트), 배포를 별도 `deploy` 잡으로 분리(`needs: council`, `if: always()`).
- Actions 2차(https://github.com/JihoKim1108/us-market-council/actions/runs/46157285440): **success** (council·deploy), claude_cli, status ok, 7/7, 스키마 재시도 1회로 복구.
- 공개 URL https://jihokim1108.github.io/us-market-council/ → HTTP 200, 본문에 2026-11-28 포함 (`reports/remote_verification.json`)

## 9단계 — 문서·독립 감사·최종 보고 ✅
- 문서: README.md, docs/RUNBOOK.md, docs/METHODOLOGY.md, docs/DECISIONS.md(D-000~D-018), docs/REQUIREMENTS.md, REPORT.md
- 독립 감사 1차: 18 ✅ / REQ-04 ❌ / REQ-18 대기 → 1차 출처 규칙 강제·보강(D-018)
- Actions 3차(https://github.com/JihoKim1108/us-market-council/actions/runs/46158552054) success — 공개 게시본
- 재감사: REQ-04 ✅, REQ-18 ❌(REPORT.md 템플릿 표시 잔존) → 작성 완료, 템플릿 표시 검사 추가, 야데니 1차 글 추가
- 최종 `make verify` 통과(`reports/verify_final.txt`)

## 후속 — 판단 경로 시각화 (사용자 요청)
- 탭 2 상단 `sec-decision-path`: 에이전트별 근거 앵커 → R1 → 반박 대상 → R3·이유 → 공감·충돌 → 반증 조건(현재 값). 테스트 `test_decision_path_joins_anchor_values`, 360/1280px 넘침 0.
- 워크플로 `mode: site_only` 추가 → 실행 https://github.com/JihoKim1108/us-market-council/actions/runs/46200943387 성공(토론·데이터 커밋 건너뜀). 공개 페이지에 섹션·7개 패널·보강된 방법론 출처 반영 확인.

## 후속 — 토론 흐름 가독성 개편 (사용자 승인: A안 즉시, B안 다음 정기 실행)
- A안: 탭 2 = 토론 지도 + 주장 중심 토론 흐름, 탭 1 지표 이름 표기·토론 흐름 링크, 0점 표기 수정. 390/1280px 넘침 0, `make verify` 통과.
- B안: R3 `responses` 스키마·검사·프롬프트·mock, 테스트 추가. 라이브 CLI 1회 스키마 확인. 다음 정기 실행부터 화면에 수용 태그 표시.

## 후속 — 첫 방문자 관점 개선 A~F (사용자 승인)
- 이번 주 한눈에, 지표 카드 변화폭·8개, 모바일 탭·2열·바로 가기, 용어 풀이, 공유 메타·이미지, 사용량 이동. 테스트 145개 통과. 상세: DECISIONS D-021.

## 후속 — 투자 판단 보조 위원회: 자산군 시각 (사용자 승인: 자산군 5 × 고정 기간 2)
- 자산군 시각(R1·R3 asset_views, CIO asset_calls), 분포(판단 위원만, 기권 별도, 3명 미만은 판단 위원 부족), 조건부 시나리오, 지난주 대비, 적중 기록(코드 채점·기준 3종), 위원별 주간 판단 기록 페이지(YYYY-MM-DD), 가드레일 검사기, "○○ 에이전트" 표기·3인칭 서술, SQLite v2.
- 비공개 라이브 사전 검증 통과(D-023). 공개 회차는 재실행하지 않음 — 다음 정기 실행부터 자산군 시각이 공개 화면에 채워짐.

## 후속 — 2026-11-28 회차 자산군 형식 재실행 (사용자 요청) ✅
- `scripts/rerun_past.py`(관측일 상한으로 미래 데이터 차단) + `run --reuse-brief`(원본 브리프 재사용), e2e 테스트 추가.
- 원래 회차 보관 후 claude_cli로 재실행: 7/7, 숫자 위반 7→0. 테스트·`make verify`·화면 넘침 0 확인 후 site_only 배포(D-024).
