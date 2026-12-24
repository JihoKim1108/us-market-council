기준일 {{ asof }} (UTC). 아래 지표는 최근 1주에 크게 움직였다. 각각 왜 움직였는지 웹에서 따로 찾아라.

{% for m in moves %}- move_id={{ m.id }}: {{ m.display }} (관측일 {{ m.obs_date }})
{% endfor %}
출력 규칙:
- reasons에 위 move_id마다 정확히 1개씩 넣는다.
- 그 기간의 그 움직임을 직접 설명하는 기사·공식 발표를 실제로 열어 확인했을 때만 found=true로 하고, reason_ko(1~2문장, 의역), date(기사 날짜 YYYY-MM-DD), source_url, source_name을 쓴다.
- 확인하지 못했으면 found=false로 하고 나머지는 빈 문자열로 둔다. 짐작으로 이유를 만들지 마라. 같은 날 있었던 일이라는 것만으로는 이유가 아니다.
