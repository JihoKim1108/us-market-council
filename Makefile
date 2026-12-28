PY := .venv/bin/python
PYTHON_BOOT ?= $(shell command -v python3.12 || command -v python3.11 || command -v python3)

.PHONY: setup test run-mock run-live site serve fidelity verify doctor

setup:
	test -x $(PY) || $(PYTHON_BOOT) -m venv .venv
	$(PY) -m pip install -q --upgrade pip
	$(PY) -m pip install -q -e '.[dev]'

test:
	$(PY) -m pytest -q

restore-v1:            # 토론형 위원회로 되돌린다(데이터는 그대로). 커밋과 push는 직접 한다
	git fetch origin backup/v1-council
	git restore --source=origin/backup/v1-council --staged --worktree -- . ':!data'

run-mock:
	$(PY) -m council fund --backend mock

run-live:
	$(PY) -m council fund --backend claude_cli

site:
	$(PY) -m council site

serve: site
	$(PY) -m http.server 8765 --directory site_dist

fidelity:
	$(PY) -m council fidelity

doctor:
	$(PY) -m council doctor

verify:
	$(PY) -m pytest -q
	$(PY) scripts/check_no_stubs.py
	$(PY) -m council fund --backend mock --date 2026-12-26
	$(PY) -m council run --backend mock --strict
	$(PY) -m council site --backend mock --check
	$(PY) scripts/leak_scan.py
	COUNCIL_IN_VERIFY=1 $(PY) scripts/check_requirements.py
