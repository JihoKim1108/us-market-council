# REPORT — US Market Council 빌드 최종 보고 (2026-11-28)

> 투자 권유 아님 · 에이전트 출력은 공개 저작 기반 프레임워크를 적용한 AI 생성물이며 해당 인물의 실제 견해가 아님 · 데이터: FRED

## 결과 링크

- 공개 대시보드: https://jihokim1108.github.io/us-market-council/
- 리포: https://github.com/JihoKim1108/us-market-council
- 마지막 Actions 실행(성공, 공개 게시본): https://github.com/JihoKim1108/us-market-council/actions/runs/46158552054
- 사이트만 재배포(판단 경로 섹션 추가, 토론 재실행 없음): https://github.com/JihoKim1108/us-market-council/actions/runs/46200943387
- 이전 Actions 실행: [46157285440](https://github.com/JihoKim1108/us-market-council/actions/runs/46157285440) 성공 · [46156817686](https://github.com/JihoKim1108/us-market-council/actions/runs/46156817686) 실패(원인 수정, D-014)

## REQ 표

`make verify`가 매핑(`config/requirements.yaml`)을 실행해 만든 결과는 `reports/requirements_result.json`에 있다. 독립 감사(서브에이전트, 증거 직접 확인) 1차에서 18개 일치, 2개 불일치(REQ-04 ❌, REQ-18 대기) → 수정 후 재감사(아래 "독립 감사" 절).

| REQ | 판정 | 증거 |
|---|---|---|
| REQ-01 새 리포·격리 | ✅ | 전역 git 설정 sha256 `aa3528f2…` 시작·종료 동일(`scripts/check_isolation.py`), 새 public 리포 생성 2026-11-28T14:50:49Z(`reports/repo_create_2026-11-28.txt`, `reports/remote_verification.json`). push 인증은 리포 로컬 설정만 사용(D-013). Python 의존성·Playwright 브라우저 모두 `.venv` 안. |
| REQ-02 FRED 키 없는 수집 | ✅ | `tests/unit/test_fred.py`(실제 CSV fixture 22개, 두 헤더 형식·결측값·신선도·실패 주입), 라이브 수집 22/22(`reports/live_fetch_2026-11-28.txt`), `data/runs/2026-11-28/anchors.json` 40개 앵커 모두 값·단위·관측일·수집 시각·출처·신선도 보유 |
| REQ-03 숫자 = 앵커 | ✅ | 음성 fixture 지어낸 숫자 10개 100% 검출(`test_fabricated_fixture_caught_100_percent`), 재생성(`test_fabricated_number_regenerated`)·표시(`test_fabricated_number_marked_when_persistent`). 라이브·Actions 전 실행 잔여 위반 0, 감사자가 공개본을 독립 재검증해 위반 0 |
| REQ-04 페르소나 카드 | ✅ (재감사 후) | 1차 출처 5개 이상·그중 2025~2026 2개 이상·최근 입장의 1차 출처 인용을 `card_problems`가 강제(`tests/unit/test_personas.py`, `test_problem_detector_requires_primary_sources`). 1차 출처 수: 야데니 7, 손더스 6, 모부신 6, 엘 에리언 9, 막스 8, 달리오 7, 그랜섬 5. 인용 1건(15단어 미만, 등록) |
| REQ-05 충실도 테스트 | ✅ | `reports/fidelity_2026-11-28_144933_initial.json` — 1인당 3문항, 7/7 통과, consistent 0.905 |
| REQ-06 토론 프로토콜 | ✅ | `test_full_mock_e2e`(단계 순서·짝짓기·중앙값 반박), 라이브 `data/runs/2026-11-28/{r1,r2,r3,cio}.json` |
| REQ-07 코드 계산 통계 | ✅ | `tests/unit/test_stats.py`, 합의 규칙 테스트, 감사자가 라이브 점수로 평균·중앙값·표준편차 재계산해 일치 |
| REQ-08 반증 조건 | ✅ | `tests/unit/test_falsifiers.py`, `test_second_run_checks_previous_falsifiers`, SQLite `falsifiers` 테이블. 실제 데이터 점검은 다음 주 회차부터 |
| REQ-09 맥락 브리프 | ✅ | `tests/unit/test_brief.py`(출처·날짜 필터, 실패 주입), `test_brief_failure_banner`, 라이브 브리프 7건 |
| REQ-10 백엔드 3종 | ✅ | `tests/unit/test_backends.py`(cli·api 계약, mock), 설정 `backend:` 한 줄 / CLI `--backend` |
| REQ-11 대시보드 | ✅ | `tests/unit/test_site.py`, `council site --check`, Playwright 360·1280px 가로 넘침 0(`reports/screens/*_report.json`), 공개 URL에서 감사자가 360px 재확인 |
| REQ-12 아카이브·SQLite | ✅ | `tests/unit/test_store.py`(저장·재로딩·mock 분리), `data/runs/2026-11-28/` 10개 JSON, `data/council.sqlite` |
| REQ-13 Actions·Pages | ✅ | 실행 [46158552054](https://github.com/JihoKim1108/us-market-council/actions/runs/46158552054) success, 공개 URL HTTP 200 + `2026-11-28` 포함(`reports/remote_verification.json`). 정기(cron) 실행은 첫 토요일에 처음 돈다 |
| REQ-14 비밀 노출 없음 | ✅ | `scripts/leak_scan.py` OK(작업 트리·`git log -p --all`·사이트, 키체인 토큰 값 메모리 비교), 감사자가 Actions 로그·공개 사이트 별도 스캔 |
| REQ-15 make verify | ✅ | `reports/verify_final.txt` exit 0, `check_no_stubs` 0건 |
| REQ-16 라이브 2종 | ✅ | 로컬: `reports/live_run_3_2026-11-28.txt`, `reports/local_live_run_meta_2026-11-28.json`(claude_cli, ok, 7/7). Actions: 46158552054(claude_cli, ok, 7/7) |
| REQ-17 사용량 | ✅ | `usage.json` 호출별 토큰·비용·시간, SQLite `usage`, 대시보드 하단 표(호출 시간 합계와 실제 실행 시간 분리) |
| REQ-18 문서 | ✅ | README(무엇인가·읽는 법·한계·면책), docs/RUNBOOK.md, docs/METHODOLOGY.md, docs/DECISIONS.md(D-000~D-018), REPORT.md(이 파일) |
| REQ-19 장애 대응 | ✅ | 백오프 `[2.0, 4.0]`·인증 무재시도·부분 결과·CIO 대체 테스트. 실제 Actions 1차 실패에서 잡이 실패로 표시됨, CLI 구조화 출력 소진은 Actions 2·3차에서 실제 복구 |
| REQ-20 질문 0회 | ✅ | 0단계 AskUserQuestion 1회 외 질문 없음(PROGRESS.md 자기 신고, 감사자가 대화 기록으로 확인) |

### 독립 감사
서브에이전트에 B3 REQ 표와 리포 경로만 주고 증거를 직접 확인하게 했다(파일·테스트·`gh run`·공개 URL·git 이력 직접 조회, 수정 금지).

- **1차 감사**: 18개 ✅. 불일치 2건 — REQ-04 ❌("1차 출처 5개 이상"이 검사되지 않아 야데니 1차 출처 2개, 그랜섬 4개), REQ-18 대기(REPORT.md 미작성). 그 밖의 지적: 하단 "총 소요"가 호출 시간 합계, 합의 규칙 사후 변경(D-012), 충실도 판정자 비독립, 분리된 deploy 잡의 부분 배포 경로 라이브 미재현, 브리프 출처 URL 중복, 로컬 실행 결과를 Actions가 덮어씀.
- **수정**: D-018 참고 — `primary` 필드와 규칙 강제, 1차 출처 보강, GMO 서한 날짜 정정, 실행 시간 표기 분리, 고치지 않은 항목은 "알려진 한계"에 기록.
- **2차 감사(재감사)**: REQ-04 ✅(좁게 통과 — 야데니가 날짜 없는 색인 페이지 2개로 5개를 채움, 그랜섬 저자 필터 페이지가 본인 글 목록으로 렌더링되지 않음 지적), REQ-18 ❌(이 절이 템플릿 표시로 남아 있었음).
- **3차 감사(최종)**: REQ-04 ✅, REQ-18 ✅ (커밋 be9900c 기준). 경미한 잔여 지적: 공개 사이트 출처 목록은 다음 실행 때 갱신, 달리오 LinkedIn 글은 봇 차단으로 감사자가 열람 불가(규칙은 그 글 없이도 충족).
- **2차 후속 조치**: 이 절 작성, `check_no_stubs`·`check_requirements`가 문서의 미완성 템플릿 표시를 실패로 잡도록 보강, 야데니 날짜 있는 1차 글 2건 추가(2026-08-12, 2026-11-07 — 게시 시각 확인), 그랜섬 필터 페이지를 비1차로 변경, 야데니 글 날짜 2026-08-16(UTC 게시일)로 정정, 로컬 1~3회차 원자료를 `reports/local_runs/`에 커밋.
- 최종 1차 출처 수(날짜 있는 1차 출처): 야데니 7(5), 손더스 6(5), 모부신 6(5), 엘 에리언 9(8), 막스 8(6), 달리오 7(3), 그랜섬 5(5).
- 이 출처 보강은 카드(`personas/*.yaml`)와 방법론 페이지에 반영되었고, `site_only` 재배포(실행 46200943387)로 공개 사이트 출처 목록도 갱신되었다. 이번 공개 회차의 토론은 보강 전 카드로 실행되었다(카드의 신념·판단 규칙 내용은 바뀌지 않음).


## 이번 회차 요약 (2026-11-28, 자산군 형식으로 재실행 — 공개 사이트 게시본)

2026-12-02 사용자 요청으로 2026-11-28 회차를 "그날 실행된 정기 회차"로 보고 새 형식(자산군 시각)으로 다시 실행했다(D-024). FRED 시계열은 원래 회차가 실제로 본 마지막 관측일에서 잘랐고(앵커 40개 값·관측일 원본과 동일), 맥락 브리프는 그날 만든 원본 7건을 재사용했다. 원래 회차는 `data/archive/2026-11-28_pre_assets/`에 보관.

- 위원회 R3 평균 **−1.29**, 중앙값 **−1.0**, 표준편차 1.16, 범위 −3~+1. 규칙 기반 스탠스: **방어 우위**
- 국면 라벨: 견조한 실물 속 신용·변동성 경고가 커지는 고금리 조정 국면
- 최종 점수: 야데니 +1, 손더스 −1, 모부신 −1, 엘 에리언 −2, 막스 −1, 달리오 −2, 그랜섬 −3 (모두 "○○ 에이전트")
- 자산군 위원회 시각(단기 1~4주 / 중기 3~12개월): 미국 주식 중립/축소 · 장기 국채 중립/중립 · 단기채·현금 확대/확대 · 하이일드 신용 축소/축소 · 달러 판단 보류(판단 위원 1명)/중립
- 합의 3건: 중기적으로 현금·단기채가 주식보다 상대적으로 유리 / 하이일드 스프레드 확대는 위험 선호 약화의 초기 신호 / 실물에는 아직 침체·신용 경색 증거 없음
- 충돌 3건: 중기 주식 조정의 성격(야데니 vs 다수) / 경계 강도(그랜섬·달리오 vs 막스·손더스) / 신용 신호 대응 시점(야데니 vs 막스·그랜섬)
- 한 줄 결론: 실물은 견조하지만 끈적한 물가, 높은 실질금리, 넓어지는 신용 스프레드 때문에 중기적으로 현금·단기채가 우위인 방어적 국면(투자 권유 아님).
- 검증: 7/7, 최초 숫자 위반 7 → 재생성 3 → 잔여 0, 스키마 재시도 0. 호출 25, 추정 비용 $2.76, 호출 시간 합계 10.3분.
- 첫 채점 예정: 단기 2026-12-26, 중기 2027-02-20 무렵(FRED 관측 후).

## 충실도 테스트 결과

`reports/fidelity_2026-11-28_144933_initial.json` (claude_cli, 판정자 sonnet). 기준: 1인당 inconsistent 0개, consistent 2개 이상.

| 에이전트 | consistent | partially | inconsistent | 통과 |
|---|---|---|---|---|
| 에드 야데니 | 3 | 0 | 0 | ✅ |
| 리즈 앤 손더스 | 2 | 1 | 0 | ✅ |
| 마이클 모부신 | 3 | 0 | 0 | ✅ |
| 모하메드 엘 에리언 | 3 | 0 | 0 | ✅ |
| 하워드 막스 | 3 | 0 | 0 | ✅ |
| 레이 달리오 | 3 | 0 | 0 | ✅ |
| 제러미 그랜섬 | 2 | 1 | 0 | ✅ |

7/7 통과, consistent 비율 0.905. 기준 미달이 없어 카드 보강은 하지 않았다.

## 검증 통계

| 실행 | 숫자 위반(최초) | 재생성 | 잔여 위반 | 스키마 재시도 | 호출 | 추정 비용(USD, CLI 클라이언트 추정) | 소요 |
|---|---|---|---|---|---|---|---|
| 로컬 라이브 1회차 (status ok_with_warnings — 합의 3건 검증 실패) | 0 | 2 (CIO 합의 구조 검증) | 0 | 0 | 25 | 2.10 | 호출 합계 8.7분 |
| 로컬 라이브 2회차 | 0 | 0 | 0 | 0 | 23 | 1.41 | 호출 합계 5.9분 |
| 로컬 라이브 3회차 | 0 | 0 | 0 | 0 | 23 | 1.53 | 호출 합계 5.9분 |
| Actions 1차(실패) | 0 | 0 | 0 | 0 (그랜섬 R1 CLI 재시도 소진) | — | — | — |
| Actions 2차 | 0 | 0 | 0 | 1 (복구) | 23 | 1.26 | 실행 3.1분 |
| Actions 3차(게시본) | 0 | 0 | 0 | 2 (복구) | 23 | 1.38 | 실행 3.4분 |

- 음성 테스트: 지어낸 숫자 10개 fixture를 100% 검출(`tests/unit/test_validate.py::test_fabricated_fixture_caught_100_percent`), 재생성·표시 경로는 mock E2E로 검증.
- 충실도 테스트 호출 42회 별도.
- 비용은 `claude -p`가 보고하는 `total_cost_usd`(구독 사용 시 클라이언트 추정치)이며 실제 청구액이 아니다.

## 사용자가 할 일

없음.

(선택) 구독 토큰이 만료되면 `docs/RUNBOOK.md`의 "토큰 재발급" 절차를 따른다:
```bash
security find-generic-password -s us-market-council-claude-oauth -w | gh secret set CLAUDE_CODE_OAUTH_TOKEN --repo JihoKim1108/us-market-council
```

## 자율 결정 목록

`docs/DECISIONS.md` 요약:
- D-000 `.venv`는 python3.12(시스템 기본 3.14 대신, Actions와 일치)
- D-002 로컬 CLI 로그인이 만료 상태 → 키체인 토큰을 subprocess 환경변수로만 주입
- D-003 `--json-schema` + `structured_output` 방식 확정(보조: 텍스트 JSON 추출)
- D-006 FRED가 일부 User-Agent를 차단 → `python-httpx` 포함 UA로 고정
- D-007 신선도는 관측 기간 종료일 기준
- D-008 2025-10 CPI 공백 → CPI·근원 CPI 전년비 "산출 불가"(보간 안 함)
- D-009 출처 URL 상태 확인, 404 2건 교체, 직접 인용은 검증된 1건만 등록
- D-010 사용자 프롬프트 stdin 전달, `--strict-mcp-config --setting-sources ""`
- D-011 브리프 사건 수 미달 시 1회 보강 요청
- D-012 CIO 합의 검증 규칙 재정의(원 규칙은 실현 불가능함을 데이터로 확인)
- D-013 SSH push 거부 → HTTPS + 리포 로컬 credential helper(전역 설정 불변)
- D-014 CLI 구조화 출력 소진 복구, Pages 배포 별도 잡 분리
- D-015 Playwright 브라우저를 `.venv` 내부에 설치
- D-016 증거 로그를 `reports/*.txt`로 커밋
- D-017 숫자 검증기 한계 인지
- D-018 독립 감사 후 수정: 1차 출처 규칙 강제·출처 보강·GMO 서한 날짜 정정·실행 시간 표기 분리
- 0단계 질문 4개는 모두 기본값(public, 토 08:17 KST, 브리프 사용, CIO opus)

## 알려진 한계

- 선행 PER, EPS 추정치, 시장 확산도, 투자심리 설문은 무료 공식 소스가 없어 제외(대시보드 "데이터 한계"에 표시).
- CPI·근원 CPI 전년비는 2025-10 FRED 결측으로 이번 회차 "산출 불가" (2026-11 CPI 발표 후 기준월이 2025-11이 되면 자동 해소).
- 페르소나는 공개 저작 기반 근사치이며 본인 견해가 아니다. 충실도 테스트도 LLM 판정자에 의존한다.
- 숫자 검증은 값 기준 대조라 우연히 같은 값은 통과할 수 있다(D-017).
- Claude 구독 사용 한도를 공유한다. 정책·한도가 바뀌면 `anthropic_api` 백엔드로 전환(RUNBOOK) — 이 경우 API 키가 필요하며 이번 빌드에서는 키가 없어 계약 테스트만 수행했다.
- 첫 회차라 "지난주 반증 조건 점검"은 "이전 회차 없음". 다음 주 실행부터 자동 점검된다.
- 충실도 판정자가 답변 모델과 같은 계열(sonnet)이라 완전히 독립적인 판정은 아니다.
- 분리된 deploy 잡에서 "부분 결과 배포 + 워크플로 실패" 경로는 라이브로 재현하지 않았다(실패 주입 테스트와 Actions 1차 실패의 잡 실패 표시로만 확인).
- 맥락 브리프의 여러 사건이 같은 출처 URL(라이브 블로그)을 공유할 수 있다.
- 로컬 라이브 실행 결과는 같은 날짜의 Actions 실행이 덮어썼다. 로컬 실행 원자료는 `reports/local_runs/run{1,2,3}_2026-11-28/`, 로그는 `reports/live_run_*_2026-11-28.txt`에 있다.
- Mauboussin·일부 Schwab 출처 URL은 봇 차단(403)으로 자동 상태 확인이 불가했다(검색 색인으로 실재 확인).
