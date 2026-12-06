# DECISIONS

자율 결정·사실 확인 기록. 날짜는 2026-11-28 기준.

## D-000 Python 버전
- 시스템 기본 python3 는 3.14.2. 의존성 휠 호환성과 GitHub Actions 일치를 위해 `.venv`는 python3.12로 만든다.

## D-001 claude CLI 플래그 확인 (`claude --help`, v2.1.332)
- 존재 확인: `--output-format`, `--model`, `--system-prompt`, `--tools`, `--allowedTools`, `--disallowedTools`, `--no-session-persistence`, `--json-schema`, `--fallback-model`, `--setting-sources`, `--strict-mcp-config`, `--max-budget-usd`. `--max-turns`는 help에 노출되지 않아 사용하지 않는다.
- `--bare`는 OAuth/키체인을 읽지 않는다고 help에 명시 → 사용 금지(지시문과 일치).

## D-002 인증 스파이크
- 로컬 `claude` CLI 로그인 세션은 만료 상태였다(`Failed to authenticate: OAuth session expired`). 응답 JSON은 `is_error: true`, 프로세스 rc=1.
- 키체인 토큰을 subprocess 환경변수 `CLAUDE_CODE_OAUTH_TOKEN`으로만 주입하면 성공(rc=0, result="pong", usage·total_cost_usd·duration_ms 반환).
- 결정: 로컬 `claude_cli` 백엔드는 환경변수 → (설정 `inject_keychain_token: true`면) 키체인 → CLI 기존 로그인 순으로 사용. 로컬 기본값은 키체인 주입 사용.
- 인증 실패 판별: `is_error: true` + result에 `authenticate`/`authentication`/`OAuth`/`401` 포함 → 즉시 중단.

## D-003 구조화 출력
- `--tools "" --json-schema '<schema>'` 조합 동작 확인: 응답 JSON에 `structured_output` 객체가 채워짐(num_turns=2). → `--json-schema` + `structured_output` 방식으로 확정. `structured_output`이 비면 `result` 텍스트에서 JSON 추출 → pydantic 검증 → 최대 2회 재시도를 보조 경로로 둔다.

## D-004 모델
- `--model opus` 호출 성공(modelUsage: claude-opus-5-5). `--model sonnet` → claude-sonnet-5-5.

## D-005 웹 도구
- `--tools "WebSearch,WebFetch" --allowedTools WebSearch WebFetch` 조합이 `-p`에서 동작(WebSearch로 2026-11-18 FOMC 의사록 항목 회수). 맥락 브리프에 이 방식 사용.

## D-006 FRED CSV
- 엔드포인트 `https://fred.stlouisfed.org/graph/fredgraph.csv?id=<ID>` 키 없이 22개 시리즈 전부 200 응답, 헤더 `observation_date`.
- 발견: 일부 User-Agent(`us-market-council/0.1` 단독, `Mozilla/5.0`)는 연결이 끊기거나 타임아웃. `python-httpx/x` 를 포함한 UA는 정상. → UA를 `us-market-council/0.1 (+github) python-httpx/<ver>` 형태로 고정하고 RUNBOOK에 기록.
- 2026-11-28 관측: GDP 최신 2026-07-01 분기 4.3%, CPI 최신 2026-10, DGS10 4.85%(2026-11-25). (코드가 매 회차 다시 수집)
- fixture: 실제 응답을 `tests/fixtures/fred/`에 저장. 용량을 줄이기 위해 원본 응답의 마지막 구간(일간 800행, 그 외 전체)만 남긴다(값 변형 없음). `DATE` 헤더 형식 테스트는 실제 CSV의 헤더 행만 `DATE`로 바꾼 사본을 쓴다(FRED 과거 포맷 재현, 값은 원본 그대로).

## D-007 신선도 기준 시점
- 허용 지연은 **관측 기간의 마지막 날**부터 센다(월간 2026-10 → 10-31 기준). 관측 시작일 기준으로 세면 정상 발표 주기의 월간·분기 지표가 모두 stale이 되어 의미가 없다.
- 직전 분기 GDP처럼 같은 시리즈의 과거 값 앵커는 시리즈 최신 관측 기준으로 신선도를 판정한다.

## D-008 CPI 전년비 산출 불가
- FRED CPIAUCSL·CPILFESL에 2025-10 관측값이 없다(셧다운 공백). 2026-10 전년비는 "산출 불가"로 표시하고 전월비·근원 PCE 전년비를 대신 제공한다. 보간하지 않는다.

## D-009 페르소나 출처 URL 검증
- 모든 카드 `sources` URL은 WebSearch 결과에서 확보했고 curl(브라우저 UA)로 상태 확인. 200이 아닌 것: morganstanley.com·eatonvance.com(Mauboussin 5건), international/advisorservices.schwab.com(2건), macromicro(1건) → 403(봇 차단, 검색 엔진 색인으로 실재 확인). 404였던 2건(principles.com 세계질서, Oaktree 책 페이지)은 공식 페이지/도서 페이지로 교체.
- 직접 인용은 Marks `On Bubble Watch`의 4단어 구절 1건만 카드에 등록(검색 결과 원문 스니펫에서 확인). 나머지는 모두 의역. 출력물의 따옴표 인용은 이 목록에 있을 때만 허용된다.
- 소속 확인 방법: 각 인물의 2026년 공개물(본인 기관 사이트·칼럼 페이지)의 게시 사실로 현역 활동을 확인하고 `affiliation_evidence`에 근거를 적었다. El-Erian의 Queens' College 직책 등 확인하지 못한 직함은 넣지 않았다.

## D-010 CLI 호출 형태 확정
- 사용자 프롬프트는 stdin으로 전달(인자 길이 한계 회피) — `echo ... | claude -p ...` 동작 확인.
- `--strict-mcp-config --setting-sources ""` 추가로 사용자·프로젝트 설정과 MCP 서버가 끼어들지 않게 함(동작 확인, rc=0).
- Anthropic SDK 2.14.0 의 서버 도구 타입: `web_search_20260318`, `web_fetch_20260318`(설치된 패키지 types에서 확인). `anthropic_api` 백엔드의 브리프 호출에 사용.
- `anthropic_api` 구조화 출력: 강제 tool_choice 의 단일 도구(`submit`, input_schema=출력 스키마) 방식.

## D-011 맥락 브리프 사건 수 보강
- 라이브 1회차(2026-11-28)에서 브리프가 조건을 통과한 사건 3개만 반환(최소 5개 미달 → partial). `settings.brief.max_attempts: 2`로 미달 시 이미 확보한 사건 목록과 범주 안내를 붙여 1회 보강 요청 후 합친다.

## D-012 CIO 합의 검증 규칙 재정의
- 최초 규칙("지지자끼리 R3 disagrees_with 관계가 한 쌍도 없어야 함")으로 라이브 1회차를 검증하니, R3 관계가 전체 스탠스 기준이라 4인 이상의 무충돌 그룹이 **존재하지 않아** 어떤 주제별 합의도 통과할 수 없었다(코드로 전수 탐색 확인).
- 새 규칙: 지지자 4명 이상 + 각 지지자는 (a) 다른 지지자 1명 이상에 R3 공감, (b) 다른 지지자 과반에 R3 불일치 표명 금지. 1회차 CIO 합의 3건에 적용하면 3건 모두 '손더스가 다른 지지자 과반과 불일치'로 여전히 실패 → 규칙이 실제 모순만 잡는 것을 확인. CIO 프롬프트에 규칙을 명시하고 재실행.

## D-013 GitHub push 경로
- `gh repo create`가 만든 SSH remote로 push 시 권한 오류(로컬 SSH 키가 이 계정에 매핑되지 않음). `gh auth setup-git`은 전역 git 설정을 바꾸므로 쓰지 않았다.
- 대신 remote를 HTTPS로 바꾸고, **리포 로컬** `.git/config`에만 `credential.https://github.com.helper = !gh auth git-credential`을 설정. 전역 설정 해시 변화 없음(aa3528f2e4cc 확인).
- Action 버전: `gh api repos/actions/<name>/releases/latest`로 확인 — checkout v7.0.1, setup-python v7.1.0, setup-node v7.1.0, configure-pages v6.0.0, upload-pages-artifact v5.0.0, deploy-pages v5.0.1 → 메이저 태그로 고정.
- Claude Code 설치: 공식 문서(code.claude.com/docs/en/setup) 확인 — 네이티브 설치 `curl -fsSL https://claude.ai/install.sh | bash`(바이너리 `~/.local/bin/claude`)가 권장, npm은 deprecated(Node 22+). 워크플로는 네이티브 설치 + 실패 시 npm 대체.
- Secret `CLAUDE_CODE_OAUTH_TOKEN`: 키체인 값을 파이프로 `gh secret set`에 전달, `gh secret list`로 이름만 확인(2026-11-28T14:50:57Z).

## D-014 Actions 1차 실패 대응
- CLI가 자체 구조화 출력 재시도를 소진하면 `subtype: error_max_structured_output_retries`를 반환한다. 이를 실패로 끝내지 않고 결과 텍스트를 자체 스키마 재시도 루프(JSON 추출 + 검증 피드백)로 넘긴다. Actions 2차에서 실제로 1회 발생해 복구됨(`schema_retries: 1`).
- `deploy-pages`를 업로드와 같은 잡에서 돌리면 방금 올린 아티팩트를 조회하지 못했다(Found 0 artifacts, 실제로는 업로드 완료). 공식 패턴대로 별도 `deploy` 잡(`needs: council`, `if: always() && uploaded`)으로 분리. council 잡이 실패해도 부분 결과는 배포되고 워크플로는 실패로 표시된다.

## D-015 Playwright 설치 위치
- 전역 캐시(~/Library/Caches) 대신 `PLAYWRIGHT_BROWSERS_PATH=.venv/ms-playwright`로 브라우저를 프로젝트 `.venv` 안에만 설치(headless shell). 스크린샷 스크립트 `scripts/screenshots.py`가 이 경로를 기본값으로 쓴다.

## D-016 증거 로그 커밋
- `.gitignore`의 `*.log` 규칙 때문에 실행 로그가 커밋되지 않아, 증거용 로그는 `reports/*.txt`로 저장해 커밋한다(유출 스캔 대상에 포함).

## D-017 숫자 검증기 한계(인지된 것)
- 값 기준 대조라서 다른 앵커와 우연히 같은 값(예: 나스닥 4주 −5.1%와 다른 맥락의 "5.1%")은 통과한다. 단위 종류(%·bp·건수) 호환 검사로 일부 줄였다. 라이브 3회·Actions 2회 실행에서 최초 생성 단계의 숫자 위반은 0건이었다.

## D-018 독립 감사 후 수정 (B8)
- 감사 지적 REQ-04: "1차 출처 5개 이상"이 스키마·테스트로 강제되지 않았고, 야데니는 1차 출처 2개(나머지는 언론 보도), 그랜섬은 4개였다. → 출처마다 `primary`(필수) 필드 추가, `card_problems`가 1차 출처 5개 이상·그중 2025~2026년 2개 이상·각 최근 입장이 1차 출처 1개 이상 인용을 검사. 야데니 QuickTakes 1차 글 3건(2026-05-10, 08-15, 08-22), 그랜섬 GMO 서한·저자 페이지 2건, 달리오 LinkedIn 글(2026-08-21)·X 글(2026-10) 추가. 보도만 근거였던 최근 입장 2건(야데니 2025-12, 달리오 2026-03-14) 삭제.
- 확인 중 발견: 그랜섬 GMO 서한 날짜 오기 수정(Let the Wild Rumpus Begin 2022-01-20, Waiting for the Last Dance 2021-01-05 — 페이지 본문으로 확인).
- 감사 지적: 대시보드 하단 "총 소요"는 호출 시간 합계였음 → "LLM 호출 시간 합계"와 run_meta 기준 "실제 실행 시간"을 나눠 표시.
- 감사가 지적했지만 고치지 않고 한계로 기록한 것: (1) 충실도 판정자가 같은 모델 계열(sonnet), (2) 합의 규칙을 라이브 1회차 이후 바꿈(D-012, 원 규칙은 데이터상 실현 불가능), (3) 분리된 deploy 잡에서 "부분 결과 배포 + 잡 실패" 경로는 라이브로 재현하지 않음(테스트와 Actions 1차 실패로 잡 실패 표시만 실증), (4) 브리프 사건 다수가 같은 출처 URL을 공유.
- 충실도 관련 사실관계: 기록된 충실도 실행 전 수정은 `render()` 인자명 충돌 버그(첫 시도는 LLM 호출 전에 TypeError로 중단, 판정 결과 없음)와 위원 명단 추가뿐이며, 판정 기준·질문·기대 입장은 바꾸지 않았다.

## D-019 판단 경로 섹션과 site_only 재배포
- 탭 2 상단에 `sec-decision-path` 추가: 에이전트별로 저장된 선택(evidence 앵커 → R1 → R2 대상 → R3 점수·이유 → 공감·충돌 → 최종 반증 조건)을 같은 회차 앵커 값과 이어 보여 준다(`council.site.build.decision_path`). 숫자는 회차의 `anchors.json`에서 가져오고 하드코딩하지 않는다. 360px에서는 점수 트랙의 작은 눈금 라벨을 숨기고 아래 텍스트로 대신한다.
- 템플릿 변경을 공개하려고 전체 회차를 다시 돌리면 공개 회차 데이터와 REPORT 수치가 바뀌므로, 워크플로에 `mode: site_only`(커밋된 데이터로 사이트만 재빌드·배포)를 추가했다. 이 재배포로 4단계 이후 보강한 페르소나 출처 목록도 방법론 페이지에 반영된다.

## D-020 토론 흐름 가독성 개편(A안)과 반박별 수용 기록(B안)
- 사용자 검토 요청에 따라 공개 사이트를 열어 확인한 문제: 받은 반박이 `c2` 같은 코드로만 주장과 연결됨, R2 열에 보낸 반박·인정·받은 반박이 섞임, 수용 여부가 R3 문단에 묻힘, 전체 반박 관계를 볼 곳이 없음, 같은 정보가 세 군데 반복, 내부 코드 노출.
- A안(이번 회차에 바로 적용): 탭 2를 "토론 지도"(`sec-debate-map`) + 주장 중심 "에이전트별 토론 흐름"(`sec-compare`)으로 교체하고, 기존 "판단 경로"와 3열 아코디언은 여기에 합쳤다. 긴 글은 앞 1~2문장 + "전체 보기". 탭 1 상세 패널은 원 지시문(B6-3)이 요구하는 항목이라 남기되 `anchor_id` 대신 지표 이름·값을 보여 주고 토론 흐름으로 가는 링크를 달았다. 0점은 "+0"이 아니라 "0"으로 표기.
- B안(다음 정기 실행부터): `R3Output.responses` 필수 필드 추가, 받은 반박과 1:1 대응을 코드가 검사. 문단에서 수용 여부를 코드로 추정해 붙이지 않는다(오판 위험). 실제 CLI 호출 1회로 새 스키마가 첫 시도에 통과하는 것을 확인(2026-11-29). 공개 회차는 다시 실행하지 않았으므로 해당 회차 화면에는 "수용 여부를 따로 기록하기 전 형식" 안내가 표시된다.

## D-021 첫 방문자 관점 개선(A~F)
- 사용자 요청으로 공개 사이트를 처음 보는 사람처럼 검토: 결론이 약 3,800px 아래, 휴대폰 첫 탭 약 11,700px, 지표 카드에 변화 맥락 없음, 용어 설명 없음, 공유 미리보기 없음, 운영용 사용량 정보가 하단에 크게 노출.
- A: 맨 위 `sec-glance`(국면·한 줄 결론·평균·7명 점수 분포·최대 합의·최대 충돌). 동점 위원은 점을 위로 쌓아 7명이 모두 보이게 했다. 모든 값은 저장된 CIO 출력과 코드 계산 통계에서만 가져온다.
- B: 핵심 카드 8개(VIX는 전체 표로), 카드에 이미 계산된 파생 앵커로 1주·4주 변화와 방향 화살표(방향만, 좋고 나쁨 아님). 하이일드 스프레드 1주/4주 변화(bp)와 VIX 1주/4주 변화(pt)를 앵커에 추가(다음 회차부터).
- C: 탭을 가로 스크롤 한 줄로, 지표 카드 2열, 고정(sticky) 섹션 바로 가기 줄, 섹션 이동 시 제목이 가려지지 않게 scroll-margin.
- D: 용어 12개 풀이(`GLOSSARY`)를 점선 밑줄 툴팁(마우스·키보드 포커스·탭)과 방법론 `m-glossary`에 표시. 툴팁은 LLM 본문이 아니라 고정 라벨에만 붙인다. 휴대폰에서는 화면 밖으로 나가지 않도록 하단 시트로 표시.
- E: meta description·og:title/description/url/image·twitter:card. 공유 이미지(1200×630)는 Pillow로 저장된 데이터만 그려 회차마다 생성(`site/og.py`). CJK 폰트가 없으면 이미지를 만들지 않고 og:image를 빼며 경고만 남긴다 — Actions에는 `fonts-noto-cjk` 설치 단계를 추가. 폰트에 "−" 글리프가 없어 이미지에는 "-"를 쓴다. Actions(Noto Sans CJK Bold)에서 배지 글자가 넓어져 틀을 넘친 것을 확인해 배지 폭을 실제 글자 폭으로 계산하고, 동점 위원 점을 위로 쌓도록 고쳤다.
- F: 하단 사용량은 합계 한 줄 + 방법론 `m-usage`(호출별 표)로 이동. REQ-17(대시보드 하단 표시)은 합계 줄로 유지. 주 버튼은 "링크 공유"·"요약 복사" 두 보조 버튼으로.

## D-022 투자 판단 보조 위원회: 자산군 시각·채점·가드레일·표기 (사용자 승인)
- 컨셉을 "투자 판단을 돕는 위원회"로 확정. 섹터 시각은 사용자 결정으로 폐기(공식 무료 섹터 가격 데이터가 없어 채점 불가, 7인 공개 저작이 섹터를 거의 다루지 않음).
- 자산군 5개 × 고정 기간 2개(단기·중기). 기간을 위원이 고르게 한 첫 시안은 한 막대에 다른 기간이 섞이는 모순이 있어(사용자 지적) 고정 기간으로 바꿨다.
- 기권 표시: 분포 막대는 판단한 위원만으로 그리고 기권 수는 따로 표기, 판단 위원 3명 미만이면 "판단 위원 부족"(사용자 지적: 기권 포함 막대가 어색함).
- 판단 기록 날짜는 YYYY-MM-DD 전체 표기(사용자 요청). 위원별 페이지 `agents/<id>.html`.
- 채점 엔진은 코드만, FRED만. 개발 중 테스트로 "채점일 이후 데이터 사용(소급 실행 시 미래 누수)" 결함을 발견해 채점일 이전 데이터만 쓰도록 고쳤다.
- 가드레일 검사기와 "○○ 에이전트" 표기, 3인칭 서술 지시를 함께 도입.
- 공개 회차(2026-11-28)는 다시 돌리지 않았다. 해당 회차 화면에는 "자산군 시각 도입 전 형식" 안내가 나오고, 다음 정기 실행부터 채워진다. 새 스키마가 실제 CLI에서 동작하는지는 공개되지 않는 임시 저장소에서 라이브 1회로 확인했다(아래 D-023).

## D-023 새 스키마 라이브 사전 검증 (비공개)
- 2026-12-02 claude_cli 라이브 1회를 공개되지 않는 임시 저장소에 실행: status ok, 7/7, 최초 숫자 위반 4건 → 재생성 2회 → 잔여 0, 가드레일·구조 위반 0, 본인 사칭 표현 0. 요약: `reports/live_smoke_assets_2026-12-02.json`(원자료는 공개하지 않음).
- 관찰: 장기 프레임워크(그랜섬·막스·모부신)는 단기에 이유를 밝히고 기권, 달러는 판단 위원 1~2명이라 CIO가 "판단 보류"와 이유를 냄 → 기권·판단 보류 설계가 의도대로 동작.
- 비용: 출력이 약 2배가 되어 회차당 클라이언트 추정 비용이 약 $1.4 → $2.6, 호출 시간 합계 약 10분(실행 시간은 병렬로 더 짧음). 워크플로 제한 시간(150분) 안.

## D-024 2026-11-28 회차를 자산군 형식으로 재실행 (사용자 요청)
- 사용자 요청: "11월 28일 토요일에 주간 실행이 수행되었다고 하고 데이터를 업데이트". D-022의 "공개 회차 재실행 안 함"을 이 요청으로 대체.
- 미래 정보 차단: `scripts/rerun_past.py`가 FRED 시계열을 원래 회차가 실제로 본 마지막 관측일(시리즈별, 보관된 anchors.json 기준)에서 자른다. 그대로 기준일만 넣으면 11-28 이후 공개된 11-26·27 일별 값(S&P 500, 금리, VIX 등 17개 앵커)이 섞이는 것을 확인했다. 자른 결과 기존 앵커 40개의 값·관측일이 원본과 모두 같고, 새 파생 앵커 4개만 추가됐다.
- 맥락 브리프는 웹 검색이라 이후 사건이 섞일 수 있어 그날 만든 원본을 재사용(`run --reuse-brief`, 원본이 status ok일 때만).
- 원래 회차는 `data/archive/2026-11-28_pre_assets/`(실행 파일)와 `data/archive/council_pre_assets_2026-11-28.sqlite`에 보관. 사이트는 `data/runs/`만 읽으므로 보관본은 게시되지 않는다.
- 결과: status ok, 7/7, 최초 숫자 위반 7 → 재생성 3 → 0, 추정 비용 $2.76. 로컬 실행(claude_cli)이며 Actions 실행이 아니다. 게시는 `mode=site_only`.

## D-025 S&P 500 이익·밸류에이션 데이터 출처 (개정 v2, RV-08·B2)
- 후보 1 S&P DJI 공개 자료: 자동 요청에 HTTP 403(봇 차단)이며, 이용약관이 자료 재배포를 금지한다. 차단을 우회하는 시도(다른 User-Agent 등)는 하지 않기로 하고 **기각**했다.
- 후보 2 FactSet Earnings Insight(매주 금요일 공개 PDF, `advantage.factset.com/.../EarningsInsight_MMDDYY.pdf`): 로그인 없이 공개되고 일반 HTTP 요청으로 받을 수 있다. FactSet 법적 고지 페이지는 자동 조회로 읽지 못했다(404/스크립트 렌더링). PDF 본문에는 "Copyright © 2026 FactSet Research Systems Inc. All rights reserved."만 있고 수치 인용을 금지하는 조항은 찾지 못했다. **채택**하되 지시문이 허용한 방식으로 한정한다. 숫자만 추출하고, 출처명·발행일·URL을 표시하며, 문장·차트·표는 옮기지 않는다. 수치(사실)는 저작권 대상이 아니라는 일반 원칙에 기댄 판단이며, 운영자가 FactSet 약관을 직접 확인해야 한다(사용자 할 일).
- 수집 지표: 선행 12개월 P/E와 5년·10년 평균, 분기 EPS 증가율(실적 시즌에는 "실적·추정 혼합"으로 표기), EPS 예상 상회 기업 비율, 가이던스 기업 수, 보고서의 지수 종가.
- 코드가 계산하는 지표:
  - 선행 EPS 수준은 지수 종가 ÷ 선행 P/E로 역산한다(P/E 반올림 때문에 ±0.3% 오차).
  - 선행 EPS 4주 변화율은 이익 수정 방향의 **대용치**다. 같은 분기 기준이면 "분기말 대비 변화율"을 연결해 계산하고, 분기가 바뀌었으면 역산 EPS로 계산한다.
  - ERP 대용치 = 100 ÷ 선행 P/E − 10년 실질금리(FRED DFII10).
  - 애널리스트별 상·하향 건수 같은 원래 의미의 이익 수정 비율은 무료 공개 출처가 없어 대용치임을 라벨에 밝힌다.
- 이력: 매주 스냅샷을 `data/council.sqlite`의 `earnings_snapshots` 표(숫자만)에 저장한다. 2026-09-04부터 12-04까지 13개 발행본은 `council earnings-backfill`로 소급 저장했다. 11-27 주(추수감사절)는 발행본이 없었다(404).
- 실패 처리: 수집이 실패해도 실행을 멈추지 않는다. 30일 안의 저장 이력이 있으면 그것을 쓰고 신선도를 표시하며(10일 초과면 stale), 이력이 없으면 "산출 불가"로 둔다. 실패는 run_meta 경고와 Actions 요약에 남는다.
- PDF 원본은 커밋하지 않는다. 테스트 픽스처 `tests/fixtures/earnings/ei_120426.txt`는 파서 검증용 수치 문장 발췌이며 게시하지 않는다.
