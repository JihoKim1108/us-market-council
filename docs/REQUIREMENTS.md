# 요구사항 (REQ) 표

검증 매핑은 `config/requirements.yaml`, 실행은 `python scripts/check_requirements.py`(또는 `make verify`의 마지막 단계)다. 결과는 `reports/requirements_result.json`에 저장된다.

| ID | 요구사항 | 최소 검증 방법 |
|---|---|---|
| REQ-01 | 새 디렉터리와 새 리포만 사용. 기존 리포, 전역 설정, 디렉터리 밖 파일은 변경 없음 | `scripts/check_isolation.py`(전역 git 설정 해시 전후 비교), 리포 생성 기록 |
| REQ-02 | FRED에서 키 없이 수집, 지표마다 값·단위·관측일·수집 시각(UTC)·출처 URL·신선도 저장 | `tests/unit/test_fred.py`(실제 CSV fixture), 라이브 수집 로그 `reports/live_fetch_2026-11-28.log` |
| REQ-03 | 서술 속 숫자가 앵커 표와 일치. 불일치 시 재생성, 그래도 실패하면 표시 | `tests/unit/test_validate.py`(음성 fixture 100% 검출), E2E 재생성·표시 테스트 |
| REQ-04 | 7인 카드: 출처 5개 이상, 2025~2026 자료 2개 이상, 최근 입장, 인용 규칙 | `tests/unit/test_personas.py` |
| REQ-05 | 충실도 테스트: 1인당 3문항 이상, LLM 판정 통과율 기록 | `reports/fidelity_*.json` |
| REQ-06 | R1 블라인드 → R2 짝 반박 → R3 수정 → CIO | E2E(mock), 라이브 라운드별 JSON |
| REQ-07 | 평균·중앙값·표준편차·범위·이동량·7×7 행렬·합의 검증은 코드가 계산 | `tests/unit/test_stats.py` |
| REQ-08 | 기계 판독형 반증 조건 저장, 다음 회차 자동 점검 | `tests/unit/test_falsifiers.py`, E2E 2회차 테스트 |
| REQ-09 | 맥락 브리프(날짜·출처 필수), 실패해도 진행 + 배너 | `tests/unit/test_brief.py`, E2E 실패 주입 |
| REQ-10 | 백엔드 3종(`claude_cli`·`anthropic_api`·`mock`) 설정 한 줄 교체 | `tests/unit/test_backends.py` |
| REQ-11 | 대시보드 3탭·추가 섹션·아카이브·방법론·면책·한국어·모바일 폭 | `tests/unit/test_site.py`, `council site --check`, 스크린샷 리포트 |
| REQ-12 | `data/runs/YYYY-MM-DD/` JSON 아카이브 + SQLite | `tests/unit/test_store.py`, 라이브 산출물 |
| REQ-13 | Actions 주간·수동 실행, Pages 배포, URL 200 + 최신 날짜 | `gh run` 결과, `curl` 검사(`reports/remote_verification.json`) |
| REQ-14 | 비밀값 노출 없음 | `scripts/leak_scan.py` |
| REQ-15 | `make verify` 전체 통과, 스텁·TODO 없음 | `make verify` 출력 |
| REQ-16 | 로컬 라이브 1회 + Actions 라이브 1회 성공 | 산출물 경로, 실행 URL |
| REQ-17 | 호출별 토큰·추정 비용·소요시간 기록, 대시보드 하단 표시 | usage 테스트 |
| REQ-18 | README, RUNBOOK, METHODOLOGY, DECISIONS, REPORT | 파일·필수 섹션 검사 |
| REQ-19 | 재시도·백오프, 부분 결과 발행(배너), 실패 시 잡 실패 | 실패 주입 테스트, 워크플로 마지막 단계 |
| REQ-20 | 0단계 이후 사용자 질문 0회 | `PROGRESS.md` 자기 신고 |
