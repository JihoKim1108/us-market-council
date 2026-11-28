PY := .venv/bin/python
PYTHON_BOOT ?= $(shell command -v python3.12 || command -v python3.11 || command -v python3)

.PHONY: setup test run-mock run-live site serve fidelity verify doctor

setup:
	test -x $(PY) || $(PYTHON_BOOT) -m venv .venv
	$(PY) -m pip install -q --upgrade pip
	$(PY) -m pip install -q -e '.[dev]'

test:
	$(PY) -m pytest -q

run-mock:
	$(PY) -m council run --backend mock

run-live:
	$(PY) -m council run --backend claude_cli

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
	$(PY) -m council run --backend mock --strict
	$(PY) -m council site --backend mock --check
	$(PY) scripts/leak_scan.py
	COUNCIL_IN_VERIFY=1 $(PY) scripts/check_requirements.py
