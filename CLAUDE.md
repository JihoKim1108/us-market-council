# us-market-council

AI 투자위원 7명이 모의 자산을 굴리는 프로젝트. 개요는 `README.md`, 설계는 `docs/fund/DESIGN.md`, 결정과 이유는 `docs/DECISIONS.md`(D-036, D-037).

## 작업 규칙

- **시작 전에 허락받기.** 무엇을 어떻게 바꿀지 계획을 먼저 보여주고, 사용자가 허락한 뒤에 파일을 고친다. main에 push하거나 배포하는 일도 계획에 적어 함께 허락받는다. 읽기, 조사, 테스트 실행은 그냥 해도 된다.
- 작업 전에 `git pull`로 최신 상태를 받는다. 여러 세션이 같은 레포를 고친다.
- API 키와 토큰 값은 출력하거나 커밋하지 않는다. 시크릿은 사용자가 직접 등록한다.
- 화면 문장은 쉬운 한국어로 쓴다.
- 위원은 실존 투자자의 공개 글에 나온 판단 방식을 적용한 AI다. "본인의 실제 견해가 아니다"라는 표기를 지우지 않는다.
- 모의 실행(mock) 결과는 공개하지 않는다.
- 지난 기록(`data/fund/`, `data/runs/`, `data/reports/`, `data/views/`)은 고치거나 지우지 않는다. 모의 성과를 믿을 수 있는 이유가 이것이다.
- 결과를 본 뒤 운용 규칙을 바꾸면 `docs/fund/DESIGN.md` 변경 기록에 이유를 남긴다.
- AI 문장에는 비중(%)·종목·매매 지시를 쓰지 않는다. 비중은 코드만 정한다.
- 원격 브랜치 `backup/v1-council`은 되돌림 지점이다. 지우거나 고치지 않는다.

## 레포 네 개

| 레포 | 맡는 것 | 주소 |
|---|---|---|
| `jihokim1108.github.io` | 랜딩페이지, 공통 디자인 원본 | https://jihokim1108.github.io/ |
| `us-market-council` | 미국 증시(AI 투자위원회 모의 운용, 매주) | /us-market-council/ |
| `kr-analyst-weekly` | 한국 증시(주간 보고서, 매주) | /kr-analyst-weekly/ |
| `apt` | 아파트(갈아타기 계산기, 매일) | /apt/ |

서로 다른 프로젝트이고 랜딩페이지가 카드로 모아 보여준다. 공통 이름은 "투자 노트"다.

위쪽 메뉴는 네 레포가 같다: 홈 · 포트폴리오(`/portfolio/`, 비중 자료와 성과·지난 비중 화면은 `kr-analyst-weekly`가 만든다) · 투자 분석(한국, 미국. 첫 화면은 주간 보고서) · 부동산. 메뉴를 바꾸려면 `partials/site-header.html`을 고치고 네 레포에 모두 복사한다.

## 명령

- 매주 순서: `python -m council report`(사실만 주간 보고서) → `views`(위원 7명의 해석) → `fund`(모의 비중). 보고서에는 의견을 넣지 않는다
- 사이트 만들고 검사: `python -m council site --check` (결과는 `site_dist/`)
- 테스트: `python -m pytest -q`
- 비밀값 검사: `python scripts/leak_scan.py`

## 배포

main에 push해도 사이트는 바뀌지 않는다. `weekly.yml`이 토요일에 돌거나, 직접 `mode=site_only`로 실행하면 AI 호출 없이 사이트만 다시 배포한다.

## 공통 디자인 (research-ui v2)

원본은 `jihokim1108.github.io`의 `assets/research-ui/v2/`다. 이 레포의 `vendor/research-ui/v2/`는 복사본이니 직접 고치지 않는다. 원본을 고친 뒤 폴더째 복사하고 `python scripts/check_ui_sync.py`로 확인한다.
