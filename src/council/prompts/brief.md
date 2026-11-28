기준일 {{ asof }} (UTC) 기준, 최근 {{ window_min }}~{{ window_max }}일({{ since }} ~ {{ asof }}) 사이 미국 시장에 영향을 준 주요 사건 {{ min_events }}~{{ max_events }}개를 조사하라.
범위: 연준(발언·의사록·결정), 물가·고용 지표 발표, 재정·정치, 지정학, 에너지, 주요 기업 실적, AI 투자.

출력 규칙:
- events[].date: 사건 날짜 YYYY-MM-DD ({{ since }} 이후)
- title_ko, summary_ko(2문장 이내, 한국어 의역), category(스키마의 선택지 중 하나)
- source_url: 실제 기사·공식 발표 URL (없으면 그 사건은 넣지 마라), source_name: 매체/기관명
- as_of: "{{ asof }}"
