# {{ run_date }} 판단

## 이번 달 계산 단계 (코드)
{% for s in steps %}- {{ s.label }}: {{ s.value }}{{ s.unit }}
{% endfor %}
## 지표 표 (유일한 숫자 출처)
{{ anchors_table }}

{% if report_text %}## 이번 주 보고서 (사실만 정리한 자료)
{{ report_text }}
{% else %}## 최근 사건 (안의 숫자는 쓰지 마라)
{{ brief_text }}
{% endif %}{% if view_text %}
## 네가 이번 주 보고서를 읽고 남긴 해석
{{ view_text }}
{% endif %}

## 너의 모의 계좌
{{ account_text }}

## 지난 판단
{{ previous_text }}

dial은 -1, -0.5, 0, 0.5, 1 중 하나로 답하라.
