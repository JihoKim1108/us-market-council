# RUNBOOK

운영·장애 대응 절차. 모든 명령은 리포 루트에서 실행한다.

## 이전 방식(토론형)으로 되돌리기

바꾸기 전 상태는 원격 브랜치 `backup/v1-council`(커밋 742fbbb)에 있다. 이 브랜치는 지우거나 고치지 않는다.
```bash
git checkout main && git pull
make restore-v1            # 코드·설정·화면만 되돌린다. data/는 그대로 둔다
git commit -m "토론형 위원회로 되돌림" && git push
gh workflow run weekly.yml -f mode=site_only      # 사이트 재배포
```
홈 카드 문구는 홈페이지 레포에서 해당 커밋을 `git revert` 한다. 모의 운용으로 다시 오려면 되돌림 커밋을 `git revert` 한다.

## 수동 실행

로컬:
```bash
make setup                 # .venv 생성 + 의존성 설치
make doctor                # 환경·인증·FRED 점검 (값은 출력하지 않음)
make run-live              # claude_cli 백엔드로 전체 회차 실행 + site_dist 생성
make fidelity              # 페르소나 충실도 테스트
make verify                # 테스트·스텁 검사·mock 실행·사이트 검사·유출 스캔·REQ 표
make serve                 # http://localhost:8765 에서 site_dist 미리보기
```
- 날짜 지정: `.venv/bin/python -m council fund --backend claude_cli --date 2027-01-02`
- 보고서와 위원회 해석만: `-m council report`, `-m council views` (Actions에서는 `mode=report_only`)
- 이전 토론형 회차 실행: `-m council run`(사이트의 첫 화면에는 나오지 않는다)
- 데이터만: `--backend data_only`

GitHub Actions:
```bash
gh workflow run weekly.yml -f backend=claude_cli
gh run watch --exit-status
```
선택지: `claude_cli`(기본), `anthropic_api`, `data_only`. `mock`은 공개 발행 금지라 선택지에 없다.

사이트 템플릿만 바꿨을 때(토론을 다시 돌리지 않고 커밋된 회차 데이터로 재배포):
```bash
gh workflow run weekly.yml -f mode=site_only
```
`site_only`는 Claude Code 설치·doctor·토론·데이터 커밋을 건너뛰고 사이트 빌드·유출 스캔·Pages 배포만 한다. 정기 실행은 항상 `full`이다.

## 모델·일정 변경

- 모델: `config/settings.yaml`의 `models` (`agent`, `brief`, `cio`, `judge`, `fallback`). 별칭(`sonnet`, `opus`)을 쓴다. `anthropic_api`용 실제 모델 ID는 `anthropic_model_ids`.
- 일정: `.github/workflows/weekly.yml`의 `cron`(UTC)과 `config/settings.yaml`의 `schedule` 표시 문구를 함께 바꾼다. 예: 토 08:17 KST = `17 23 * * 5`.
- 동시 실행 수: `concurrency`(기본 3). 재시도: `retries`.

## 토큰 재발급

구독 OAuth 토큰이 만료되면 Actions의 doctor/run 단계에서 `authentication`/`OAuth` 오류로 즉시 실패한다(재시도하지 않음).

1. 로컬에서 새 토큰 발급: `claude setup-token`
2. 키체인에 저장(로컬 실행용):
   ```bash
   security add-generic-password -U -s us-market-council-claude-oauth -a "$USER" -w
   ```
   (`-w` 뒤에 값을 쓰지 말고 프롬프트에 붙여넣는다)
3. GitHub Secret 갱신(값은 화면에 출력하지 않음):
   ```bash
   security find-generic-password -s us-market-council-claude-oauth -w | gh secret set CLAUDE_CODE_OAUTH_TOKEN --repo JihoKim1108/us-market-council
   ```
4. 확인: `gh secret list --repo JihoKim1108/us-market-council` → `gh workflow run weekly.yml`

## 장애별 대응

| 증상 | 원인 | 조치 |
|---|---|---|
| `발행 지연: M/D 회차` Issue | 토요일 회차가 없음(`overdue.yml`) | weekly-council 기록에서 실패 단계를 확인하고 다시 실행. 그 주에 못 내면 `config/missed_issues.yaml`에 원인 기록 |
| doctor `FRED FAIL: HTTP 403` | FRED가 키 없는 CSV 요청을 거부 | 몇 시간 뒤 재실행. 반복되면 `FRED_API_KEY` Secret 등록(API 경로 사용) |
| `인증 실패로 즉시 중단` (exit 2) | OAuth 토큰 만료·폐기 | 위 "토큰 재발급" |
| `transient errors exhausted` / rate_limit | 구독 사용 한도·과부하 | 몇 시간 뒤 수동 재실행. 반복되면 `concurrency`를 1~2로 낮추거나 API 키 백엔드로 전환 |
| 일부 에이전트 누락 (status `partial`, exit 1) | 스키마 위반 반복 | `data/runs/<날짜>/r1.json`의 `checks.<agent>.error` 확인, 프롬프트(`src/council/prompts/`) 조정 |
| `CIO opus 호출 실패 → sonnet로 대체` 경고 | opus 사용 불가 | 자동 대체됨. 지속되면 `models.cio`를 `sonnet`으로 |
| `미검증 수치 N건` 배너 | 재생성 후에도 앵커 밖 숫자 | 해당 문장은 `[⚠ 미검증 수치]`로 표시됨. 프롬프트 지시 강화 |
| 맥락 브리프 failed 배너 | 웹 검색 실패·출처 없는 사건만 반환 | 파이프라인은 계속됨. `python -m council brief`로 단독 재현 |
| FRED 시리즈 수집 실패 경고 | FRED 일시 장애·차단 | 해당 앵커만 `산출 불가`. Actions 러너에서 반복되면 아래 FRED API 키 등록 |
| Pages URL 404 | Pages 미활성 | `gh api -X POST repos/JihoKim1108/us-market-council/pages -f build_type=workflow` |
| 데이터 커밋 push 충돌 | 동시 커밋 | 워크플로가 `git pull --rebase` 후 push. 실패 시 수동 재실행 |

FRED CSV 엔드포인트가 러너에서 막히면: https://fred.stlouisfed.org/docs/api/api_key.html 에서 무료 키를 발급받아
```bash
gh secret set FRED_API_KEY --repo JihoKim1108/us-market-council
```
로 등록한다(프롬프트에 붙여넣기). 수집기는 CSV 실패 시 자동으로 공식 API를 쓴다. 또한 FRED는 일부 User-Agent를 차단한다(D-006). `config/settings.yaml`의 `fred.user_agent`를 바꿀 때는 `python-httpx`를 포함시킨다.

## API 키 백엔드로 전환

구독 정책이 바뀌거나 한도가 부족하면:
1. Anthropic Console에서 API 키 발급 → `gh secret set ANTHROPIC_API_KEY --repo JihoKim1108/us-market-council`
2. 수동: `gh workflow run weekly.yml -f backend=anthropic_api`
3. 정기 실행까지 바꾸려면 워크플로의 기본값 `'claude_cli'`를 `'anthropic_api'`로 바꾸고, 로컬은 `config/settings.yaml`의 `backend: anthropic_api`.
4. 비용 추정이 필요하면 `config/settings.yaml`에 `pricing_usd_per_mtok: {sonnet: {input: …, output: …}}`를 공식 가격표로 채운다(없으면 "추정 불가"로 표시).

## 페르소나 카드 갱신

1. 대상 인물의 최신 공개 자료(본인 기관·칼럼 페이지)를 확인해 `personas/<id>.yaml`의 `sources`, `recent_public_stance`, `affiliation`, `affiliation_checked_on`, `last_reviewed`를 갱신한다. 유료 자료는 쓰지 않는다.
2. 직접 인용은 `sources[].quote`에만, 15단어 미만, 원문에서 확인한 것만.
3. `.venv/bin/python -m pytest tests/unit/test_personas.py` 통과 확인.
4. 충실도 재테스트: `.venv/bin/python -m council fidelity --agents <id> --label recheck`
5. 커밋·push.

## 정기 유지보수 (개정 v2)
- **발표 일정 파일** `config/calendar.yaml`: 연준(FOMC)·BLS·BEA 공식 일정표에서만 날짜를 옮긴다. 마지막 날짜가 60일 안으로 들어오면 실행 요약에 경고가 뜬다. 그때 공식 페이지에서 다음 해 일정을 확인해 `source_url`과 함께 추가하고 `checked_on`을 고친다. 연준이 잠정으로 표기한 FOMC 일정은 확정 공지 후 다시 확인한다.
- **FactSet Earnings Insight**: 주간 PDF 주소 규칙이나 문장 형식이 바뀌면 실적 앵커가 결측으로 표시되고 실행 요약에 남는다. `tests/fixtures/earnings/`로 파서를 고친 뒤 다음 회차에서 확인한다. 이용 조건이 바뀌면 D-025를 다시 본다.
- **디자인 시스템**: 허브(`jihokim1108.github.io/assets/research-ui/v2`)를 고친 뒤 `vendor/research-ui/v1`에 복사하고 `make verify`(ui-sync 검사 포함)를 돌린다. 해시가 다르면 CI가 실패한다.
- **과거 회차 재생성**: `python scripts/rerun_past.py <회차일> <보관 폴더>`. 원본 회차 폴더와 DB는 먼저 `data/archive/`로 보관한다(D-028). 재생성한 회차의 `run_meta.json`에 `regeneration: {label, at, text}`를 넣으면 대시보드에 안내가 표시된다.
